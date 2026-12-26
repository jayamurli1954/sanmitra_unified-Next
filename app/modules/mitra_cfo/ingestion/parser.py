"""Deterministic, bounded XLSX financial workbook parser (C-01..C-04, CD-02..CD-05)."""

from __future__ import annotations

import io
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from openpyxl import load_workbook

from app.modules.mitra_cfo.ingestion.workbook_security import (
    MAX_AGGREGATE_CELLS,
    MAX_CELL_LENGTH,
    MAX_COLS_PER_SHEET,
    MAX_ROWS_PER_SHEET,
    MAX_SHEETS,
    PARSE_TIMEOUT_SECONDS,
    WorkbookSecurityError,
    validate_xlsx_bytes,
)

_CENT = Decimal("0.01")
_MAX_MONEY = Decimal("9999999999999999.99")  # NUMERIC(18, 2) max
_HEADER_SCAN_ROWS = 20

_SHEET_ALIASES = {
    "summary": {"summary", "balances", "overview", "snapshot"},
    "receivables": {"receivables", "receivable", "bills receivable", "debtors", "sundry debtors", "ar"},
    "payables": {"payables", "payable", "bills payable", "creditors", "sundry creditors", "ap"},
}

_SUMMARY_ALIASES = {
    "company_id": {"company id", "company code", "entity id"},
    "company_name": {"company name", "entity name", "business name"},
    "as_of_date": {"as of date", "as on date", "as of", "as on", "report date", "snapshot date"},
    "currency": {"currency", "currency code"},
    "cash_and_bank": {"cash and bank balance", "cash and bank", "cash bank balance", "cash balance", "closing cash"},
    "income_fytd": {"income fytd", "income ytd", "sales ytd", "revenue ytd", "total income"},
    "expense_fytd": {"expense fytd", "expenses fytd", "expense ytd", "expenses ytd", "total expenses"},
    "receivables_control_total": {"receivables control total", "ar control total", "total receivables control"},
    "payables_control_total": {"payables control total", "ap control total", "total payables control"},
    "financial_year_start": {"financial year start", "fy start", "books beginning from"},
    "gst_registration_type": {"gst registration type", "gst type", "registration type"},
    "gst_payable": {"gst payable", "net gst payable", "gst liability"},
}

_COLUMN_ALIASES = {
    "party": {"party", "party name", "partys name", "party s name", "customer", "customer name", "vendor", "vendor name", "supplier", "supplier name"},
    "bill_no": {"bill no", "bill number", "invoice no", "invoice number", "doc no", "document no", "ref no", "voucher no"},
    "bill_date": {"bill date", "invoice date", "document date", "doc date", "voucher date"},
    "due_date": {"due date", "due on", "payment due", "due by"},
    "pending_amount": {"pending amount", "pending", "outstanding", "outstanding amount", "balance due", "amount due"},
    "original_amount": {"original amount", "invoice amount", "bill amount", "gross amount"},
    "paid_amount": {"paid amount", "amount paid", "received amount", "settled amount"},
    "currency": {"currency", "currency code", "curr"},
    "transaction_type": {"transaction type", "txn type", "entry type", "voucher type", "doc type", "document type"},
}

_UNSUPPORTED_TXN_TYPES = (
    "credit note",
    "credit_note",
    "creditnote",
    "cn",
    "advance",
    "customer advance",
    "supplier advance",
    "overpayment",
    "over payment",
    "refund",
    "on account",
    "on_account",
    "debit note",
    "debit_note",
    "opening adjustment",
)

# FI-R04: Explicit allowlist for non-blank transaction types (blank is permitted with contract disclosure).
_ALLOWED_TXN_TYPES = frozenset(
    {
        "invoice",
        "sales invoice",
        "tax invoice",
        "ordinary invoice",
        "bill",
        "purchase bill",
        "vendor bill",
        "supplier bill",
        "ordinary bill",
    }
)

# FI-R02: Strict digit-grouping patterns (international 100,000.00 or Indian 1,00,000.00 or plain 100000.00).
_PLAIN_NUM_RE = re.compile(r"^\d+(\.\d+)?$")
_INTL_GROUP_RE = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$")
_IN_GROUP_RE = re.compile(r"^\d{1,2}(,\d{2})*,\d{3}(\.\d+)?$")
_CURRENCY_PREFIX_RE = re.compile(r"^(?:₹|Rs\.?|INR)\s*", re.IGNORECASE)
_MAX_EXPONENT_ABS = 30
_MAX_RAW_MONEY_LEN = 100

_GST_REG_TYPES = frozenset({"regular", "composition", "unregistered"})
_DRCR_RE = re.compile(r"\s+\b(dr|cr)\s*$", re.IGNORECASE)


@dataclass
class ParseIssue:
    severity: str  # 'error' | 'warning'
    code: str
    message: str
    source_sheet: str | None = None
    source_row: int | None = None
    field_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "source_sheet": self.source_sheet,
            "source_row": self.source_row,
            "field_name": self.field_name,
        }


@dataclass
class ParseResult:
    status: str  # 'accepted' | 'rejected'
    summary: dict[str, Any] = field(default_factory=dict)
    items: list[dict[str, Any]] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)

    def to_snapshot_v1(self, *, source_type: str = "manual_xlsx") -> Any:
        """Convert an accepted ParseResult into the canonical frozen SnapshotSchemaV1 contract."""
        from app.modules.mitra_cfo.ingestion.schemas import build_snapshot_v1

        if self.status != "accepted":
            raise ValueError("Cannot build SnapshotSchemaV1 from a rejected ParseResult.")
        return build_snapshot_v1(self.summary, self.items, source_type=source_type)  # type: ignore[arg-type]


def _norm(value: Any) -> str:
    text = str(value or "").strip().lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _match_alias(value: Any, aliases: dict[str, set[str]]) -> str | None:
    key = _norm(value)
    if not key:
        return None
    for canonical, names in aliases.items():
        if key in names:
            return canonical
    return None


def _check_deadline(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise WorkbookSecurityError("PARSE_TIMEOUT", "Workbook parsing exceeded the 10-second time limit.")


def _check_cell_length(value: Any, sheet: str, row_no: int) -> None:
    if isinstance(value, str) and len(value) > MAX_CELL_LENGTH:
        raise WorkbookSecurityError(
            "CELL_LENGTH_EXCEEDED",
            f"Cell value in {sheet} row {row_no} exceeds the 500-character limit.",
        )


def _indian_fy_start(as_of: date) -> date:
    year = as_of.year if as_of.month >= 4 else as_of.year - 1
    return date(year, 4, 1)


def _parse_money(
    value: Any,
    *,
    field_name: str,
    sheet: str,
    row_no: int,
    side: str | None = None,
    required: bool = True,
    issues: list[ParseIssue],
) -> tuple[Decimal | None, str | None]:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            issues.append(ParseIssue("error", "MISSING_REQUIRED_AMOUNT", f"{field_name} is required.", sheet, row_no, field_name))
        return None, None

    if isinstance(value, bool):
        issues.append(ParseIssue("error", "INVALID_AMOUNT", f"{field_name} must be a numeric amount.", sheet, row_no, field_name))
        return None, None

    # FI-R02: Reject overly long raw monetary strings BEFORE validation (never silently truncate).
    full_raw = str(value).strip()
    if len(full_raw) > _MAX_RAW_MONEY_LEN:
        issues.append(
            ParseIssue("error", "INVALID_AMOUNT", f"{field_name} exceeds the maximum raw monetary text length.", sheet, row_no, field_name)
        )
        return None, None
    raw_text = full_raw

    sign = Decimal("1")

    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        # Convert float safely via str(), then validate exponent & magnitude before quantizing.
        try:
            dec = Decimal(str(value))
        except (InvalidOperation, ValueError, OverflowError):
            issues.append(ParseIssue("error", "INVALID_AMOUNT", f"{field_name} is not a valid decimal amount.", sheet, row_no, field_name))
            return None, raw_text
    else:
        cleaned = raw_text
        # FI-R02: Strip at most one leading accepted currency marker (INR / ₹ / Rs.).
        curr_match = _CURRENCY_PREFIX_RE.match(cleaned)
        if curr_match:
            cleaned = cleaned[curr_match.end() :].strip()

        drcr_match = _DRCR_RE.search(cleaned)
        has_drcr = drcr_match is not None
        drcr_suffix = ""
        if drcr_match:
            drcr_suffix = drcr_match.group(1).lower()
            cleaned = cleaned[: drcr_match.start()].strip()

        has_outer_minus = cleaned.startswith("-")
        has_outer_plus = cleaned.startswith("+")
        if has_outer_minus or has_outer_plus:
            cleaned = cleaned[1:].strip()

        has_parens = cleaned.startswith("(") and cleaned.endswith(")")
        if has_parens:
            cleaned = cleaned[1:-1].strip()

        has_minus = has_outer_minus or cleaned.startswith("-")
        has_plus = has_outer_plus or cleaned.startswith("+")
        if cleaned.startswith("-") or cleaned.startswith("+"):
            cleaned = cleaned[1:].strip()

        # FI-R02: Reject conflicting sign notations (-500 Cr, (500) Cr, -(500), (-500), (+500), etc.).
        if sum((1 if has_parens else 0, 1 if has_drcr else 0, 1 if (has_minus or has_plus) else 0)) > 1:
            issues.append(
                ParseIssue(
                    "error",
                    "CONFLICTING_SIGN_NOTATION",
                    f"{field_name} uses conflicting sign notations (combine only one of minus, parentheses, or Dr/Cr).",
                    sheet,
                    row_no,
                    field_name,
                )
            )
            return None, raw_text

        if has_minus or has_plus:
            if has_minus:
                sign = Decimal("-1")
        elif has_parens:
            sign = Decimal("-1")
        elif has_drcr:
            if side == "receivables" and drcr_suffix == "cr":
                sign = Decimal("-1")
            elif side == "payables" and drcr_suffix == "dr":
                sign = Decimal("-1")

        # Reject scientific notation like 1E1000 and malformed digit grouping like 1,2,3.00.
        if not (_PLAIN_NUM_RE.match(cleaned) or _INTL_GROUP_RE.match(cleaned) or _IN_GROUP_RE.match(cleaned)):
            issues.append(
                ParseIssue(
                    "error",
                    "INVALID_AMOUNT",
                    f"{field_name} has invalid numeric syntax or digit grouping.",
                    sheet,
                    row_no,
                    field_name,
                )
            )
            return None, raw_text

        unsigned_str = cleaned.replace(",", "")
        try:
            dec = Decimal(unsigned_str)
        except (InvalidOperation, ValueError, OverflowError):
            issues.append(ParseIssue("error", "INVALID_AMOUNT", f"{field_name} is not a valid decimal amount.", sheet, row_no, field_name))
            return None, raw_text

    # FI-R01: Validate finite, exponent bounds, and magnitude BEFORE quantizing!
    if not dec.is_finite():
        issues.append(ParseIssue("error", "INVALID_AMOUNT", f"{field_name} must be a finite amount.", sheet, row_no, field_name))
        return None, raw_text

    exp = dec.as_tuple().exponent
    if isinstance(exp, int) and abs(exp) > _MAX_EXPONENT_ABS:
        issues.append(ParseIssue("error", "AMOUNT_OUT_OF_RANGE", f"{field_name} exponent is outside supported bounds.", sheet, row_no, field_name))
        return None, raw_text

    if abs(dec) > _MAX_MONEY:
        issues.append(ParseIssue("error", "AMOUNT_OUT_OF_RANGE", f"{field_name} exceeds the maximum supported magnitude.", sheet, row_no, field_name))
        return None, raw_text

    try:
        dec = (dec * sign).quantize(_CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, OverflowError, ValueError):
        issues.append(ParseIssue("error", "AMOUNT_OUT_OF_RANGE", f"{field_name} could not be rounded safely within supported bounds.", sheet, row_no, field_name))
        return None, raw_text

    if abs(dec) > _MAX_MONEY:
        issues.append(ParseIssue("error", "AMOUNT_OUT_OF_RANGE", f"{field_name} exceeds the maximum supported magnitude.", sheet, row_no, field_name))
        return None, raw_text

    if dec < 0:
        if field_name == "cash_and_bank":
            msg = (
                "Negative cash/bank balances (e.g., bank overdrafts) are legitimate accounting positions "
                "but are not supported by the MVP ingestion contract v1.0."
            )
            code = "UNSUPPORTED_OVERDRAFT_BALANCE"
        else:
            msg = (
                "Negative open balances (e.g., credit notes, advances, or overpayments) are legitimate "
                "accounting transactions but are not supported by the MVP ingestion contract v1.0."
            )
            code = "UNSUPPORTED_NEGATIVE_BALANCE"
        issues.append(ParseIssue("error", code, msg, sheet, row_no, field_name))
        return None, raw_text

    return dec, raw_text


def _parse_date(
    value: Any,
    *,
    field_name: str,
    sheet: str,
    row_no: int,
    required: bool = True,
    issues: list[ParseIssue],
) -> date | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            issues.append(ParseIssue("error", "MISSING_REQUIRED_DATE", f"{field_name} is required.", sheet, row_no, field_name))
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    issues.append(
        ParseIssue(
            "error",
            "INVALID_DATE",
            f"{field_name} must use YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY, or DD-MMM-YYYY format.",
            sheet,
            row_no,
            field_name,
        )
    )
    return None


def _reconcile_side(
    side: str,
    detail_total: Decimal,
    control_total: Decimal | None,
    issues: list[ParseIssue],
) -> str:
    if control_total is None:
        issues.append(
            ParseIssue(
                "warning",
                "CONTROL_TOTAL_UNAVAILABLE",
                f"{side.title()} control total was not supplied; detail total is not independently reconciled.",
                "Summary",
                None,
                f"{side}_control_total",
            )
        )
        return "not_independently_reconciled"
    if detail_total == control_total:
        return "reconciled"
    issues.append(
        ParseIssue(
            "error",
            "CONTROL_TOTAL_MISMATCH",
            f"{side.title()} detail total does not match the supplied control total; report generation is blocked.",
            "Summary",
            None,
            f"{side}_control_total",
        )
    )
    return "reconciliation_failed"


def _iter_bounded_rows(
    ws: Any,
    sheet_name: str,
    deadline: float,
    cell_budget: list[int],
) -> list[tuple[int, tuple[Any, ...]]]:
    """Iterate rows safely while ignoring misleading Excel <dimension> metadata."""
    try:
        ws.reset_dimensions()
    except Exception:
        pass
    out: list[tuple[int, tuple[Any, ...]]] = []
    for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
        _check_deadline(deadline)
        if row_no > MAX_ROWS_PER_SHEET:
            raise WorkbookSecurityError(
                "ROW_LIMIT_EXCEEDED",
                f"Sheet '{sheet_name}' exceeds the {MAX_ROWS_PER_SHEET}-row limit (silent truncation is prohibited).",
            )
        if len(row) > MAX_COLS_PER_SHEET:
            raise WorkbookSecurityError(
                "COLUMN_LIMIT_EXCEEDED",
                f"Sheet '{sheet_name}' exceeds the {MAX_COLS_PER_SHEET}-column limit.",
            )
        cell_budget[0] += len(row)
        if cell_budget[0] > MAX_AGGREGATE_CELLS:
            raise WorkbookSecurityError(
                "CELL_BUDGET_EXCEEDED",
                "Workbook exceeds the aggregate cell-processing safety budget.",
            )
        for val in row:
            _check_cell_length(val, sheet_name, row_no)
        out.append((row_no, tuple(row)))
    return out


def parse_financial_workbook(
    content: bytes,
    *,
    filename: str | None = None,
    timeout_seconds: float = PARSE_TIMEOUT_SECONDS,
) -> ParseResult:
    """Validate and parse an uploaded XLSX workbook into normalized financial records."""
    deadline = time.monotonic() + timeout_seconds
    issues: list[ParseIssue] = []

    try:
        validate_xlsx_bytes(content, filename=filename)
    except WorkbookSecurityError as exc:
        return ParseResult(
            status="rejected",
            summary={"ar_reconciliation_status": "not_evaluated", "ap_reconciliation_status": "not_evaluated"},
            issues=[ParseIssue("error", exc.code, exc.message)],
        )

    _check_deadline_result: WorkbookSecurityError | None = None
    wb = None
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        if len(wb.sheetnames) > MAX_SHEETS:
            return ParseResult(
                status="rejected",
                summary={"ar_reconciliation_status": "not_evaluated", "ap_reconciliation_status": "not_evaluated"},
                issues=[ParseIssue("error", "SHEET_LIMIT_EXCEEDED", f"Workbook exceeds the {MAX_SHEETS}-sheet limit.")],
            )

        matched_sheets: dict[str, str] = {}
        for name in wb.sheetnames:
            canonical = _match_alias(name, _SHEET_ALIASES)
            if canonical:
                if canonical in matched_sheets:
                    return ParseResult(
                        status="rejected",
                        summary={"ar_reconciliation_status": "not_evaluated", "ap_reconciliation_status": "not_evaluated"},
                        issues=[ParseIssue("error", "AMBIGUOUS_SHEET", f"Multiple sheets match '{canonical}'.", name)],
                    )
                matched_sheets[canonical] = name

        missing_sheets = [s for s in ("summary", "receivables", "payables") if s not in matched_sheets]
        if missing_sheets:
            return ParseResult(
                status="rejected",
                summary={"ar_reconciliation_status": "not_evaluated", "ap_reconciliation_status": "not_evaluated"},
                issues=[
                    ParseIssue(
                        "error",
                        "MISSING_REQUIRED_SHEET",
                        f"Missing required worksheet(s): {', '.join(s.title() for s in missing_sheets)}.",
                    )
                ],
            )

        cell_budget = [0]
        summary_name = matched_sheets["summary"]
        summary_rows = _iter_bounded_rows(wb[summary_name], summary_name, deadline, cell_budget)

        raw_summary: dict[str, Any] = {}
        summary_lineage: dict[str, int] = {}
        for row_no, row in summary_rows:
            if not any(v not in (None, "") for v in row):
                continue
            first_idx = next((i for i, v in enumerate(row) if v not in (None, "")), None)
            if first_idx is None or first_idx + 1 >= len(row):
                continue
            key = _match_alias(row[first_idx], _SUMMARY_ALIASES)
            if not key:
                continue
            if key in raw_summary:
                issues.append(
                    ParseIssue("error", "DUPLICATE_SUMMARY_KEY", f"Duplicate Summary field '{key}'.", summary_name, row_no, key)
                )
                continue
            raw_summary[key] = row[first_idx + 1]
            summary_lineage[key] = row_no

        company_id_val = raw_summary.get("company_id")
        company_id = str(company_id_val).strip() if company_id_val is not None else ""
        if not company_id:
            issues.append(ParseIssue("error", "MISSING_SUMMARY_FIELD", "Summary field 'Company ID' is required.", summary_name, None, "company_id"))
        elif len(company_id) > 80:
            issues.append(
                ParseIssue("error", "FIELD_LENGTH_EXCEEDED", "Company ID exceeds the 80-character limit (silent truncation is prohibited).", summary_name, summary_lineage.get("company_id"), "company_id")
            )
            company_id = ""
        company_name_val = raw_summary.get("company_name")
        company_name = str(company_name_val).strip() if company_name_val is not None else ""
        if not company_name:
            issues.append(ParseIssue("error", "MISSING_SUMMARY_FIELD", "Summary field 'Company Name' is required.", summary_name, None, "company_name"))
        elif len(company_name) > 160:
            issues.append(
                ParseIssue("error", "FIELD_LENGTH_EXCEEDED", "Company Name exceeds the 160-character limit (silent truncation is prohibited).", summary_name, summary_lineage.get("company_name"), "company_name")
            )
            company_name = ""

        as_of_date = _parse_date(
            raw_summary.get("as_of_date"),
            field_name="as_of_date",
            sheet=summary_name,
            row_no=summary_lineage.get("as_of_date", 1),
            required=True,
            issues=issues,
        )

        currency_raw = str(raw_summary.get("currency") or "").strip().upper()
        if not currency_raw:
            issues.append(ParseIssue("error", "MISSING_SUMMARY_FIELD", "Summary field 'Currency' is required.", summary_name, None, "currency"))
        elif currency_raw != "INR":
            issues.append(ParseIssue("error", "UNSUPPORTED_CURRENCY", "Only INR is supported in the MVP ingestion contract.", summary_name, summary_lineage.get("currency"), "currency"))

        cash_and_bank, _ = _parse_money(
            raw_summary.get("cash_and_bank"),
            field_name="cash_and_bank",
            sheet=summary_name,
            row_no=summary_lineage.get("cash_and_bank", 1),
            required=True,
            issues=issues,
        )
        income_fytd, _ = _parse_money(
            raw_summary.get("income_fytd"),
            field_name="income_fytd",
            sheet=summary_name,
            row_no=summary_lineage.get("income_fytd", 1),
            required=False,
            issues=issues,
        )
        expense_fytd, _ = _parse_money(
            raw_summary.get("expense_fytd"),
            field_name="expense_fytd",
            sheet=summary_name,
            row_no=summary_lineage.get("expense_fytd", 1),
            required=False,
            issues=issues,
        )
        gst_payable, _ = _parse_money(
            raw_summary.get("gst_payable"),
            field_name="gst_payable",
            sheet=summary_name,
            row_no=summary_lineage.get("gst_payable", 1),
            required=False,
            issues=issues,
        )
        ar_control, _ = _parse_money(
            raw_summary.get("receivables_control_total"),
            field_name="receivables_control_total",
            sheet=summary_name,
            row_no=summary_lineage.get("receivables_control_total", 1),
            required=False,
            issues=issues,
        )
        ap_control, _ = _parse_money(
            raw_summary.get("payables_control_total"),
            field_name="payables_control_total",
            sheet=summary_name,
            row_no=summary_lineage.get("payables_control_total", 1),
            required=False,
            issues=issues,
        )

        fy_start = _parse_date(
            raw_summary.get("financial_year_start"),
            field_name="financial_year_start",
            sheet=summary_name,
            row_no=summary_lineage.get("financial_year_start", 1),
            required=False,
            issues=issues,
        )
        if fy_start is None and as_of_date is not None:
            fy_start = _indian_fy_start(as_of_date)
            issues.append(
                ParseIssue(
                    "warning",
                    "DEFAULT_FY_START_APPLIED",
                    "Financial year start was omitted; defaulted to Indian FY start (1 April).",
                    summary_name,
                    None,
                    "financial_year_start",
                )
            )
        elif fy_start is not None and as_of_date is not None and fy_start > as_of_date:
            issues.append(
                ParseIssue(
                    "error",
                    "INVALID_FY_START",
                    "Financial year start cannot be after the reporting as-of date.",
                    summary_name,
                    summary_lineage.get("financial_year_start"),
                    "financial_year_start",
                )
            )

        gst_reg = str(raw_summary.get("gst_registration_type") or "").strip().lower() or None
        if gst_reg is not None and gst_reg not in _GST_REG_TYPES:
            issues.append(
                ParseIssue("error", "INVALID_GST_REGISTRATION_TYPE", "GST registration type must be regular, composition, or unregistered.", summary_name, summary_lineage.get("gst_registration_type"), "gst_registration_type")
            )

        items: list[dict[str, Any]] = []
        side_totals: dict[str, Decimal] = {"receivables": Decimal("0.00"), "payables": Decimal("0.00")}
        side_counts: dict[str, int] = {"receivables": 0, "payables": 0}
        unknown_due_counts: dict[str, int] = {"receivables": 0, "payables": 0}
        unknown_due_totals: dict[str, Decimal] = {"receivables": Decimal("0.00"), "payables": Decimal("0.00")}

        for side in ("receivables", "payables"):
            sheet_name = matched_sheets[side]
            sheet_rows = _iter_bounded_rows(wb[sheet_name], sheet_name, deadline, cell_budget)
            if not sheet_rows:
                issues.append(ParseIssue("error", "EMPTY_SHEET", f"{side.title()} sheet is empty and has no header row.", sheet_name))
                continue

            header_row_pos: int | None = None
            col_map: dict[str, int] = {}
            for pos, (r_no, row) in enumerate(sheet_rows[:_HEADER_SCAN_ROWS]):
                candidate: dict[str, int] = {}
                ambiguous = False
                for col_idx, cell in enumerate(row):
                    canon = _match_alias(cell, _COLUMN_ALIASES)
                    if not canon:
                        continue
                    if canon in candidate:
                        issues.append(ParseIssue("error", "AMBIGUOUS_HEADER", f"Duplicate column header matching '{canon}'.", sheet_name, r_no, canon))
                        ambiguous = True
                        break
                    candidate[canon] = col_idx
                if ambiguous:
                    header_row_pos = -1
                    break
                if "party" in candidate and "pending_amount" in candidate:
                    header_row_pos = pos
                    col_map = candidate
                    break

            if header_row_pos == -1:
                continue
            if header_row_pos is None:
                issues.append(ParseIssue("error", "MISSING_REQUIRED_HEADERS", f"{side.title()} sheet is missing required header row.", sheet_name))
                continue

            req_cols = ("party", "bill_no", "bill_date", "pending_amount")
            missing_cols = [c for c in req_cols if c not in col_map]
            if missing_cols:
                issues.append(ParseIssue("error", "MISSING_REQUIRED_HEADERS", f"{side.title()} missing column(s): {', '.join(missing_cols)}.", sheet_name))
                continue

            seen_keys: set[tuple[str, str]] = set()
            for r_no, row in sheet_rows[header_row_pos + 1 :]:
                _check_deadline(deadline)
                if not any(v not in (None, "") for v in row):
                    continue

                def _get(col: str) -> Any:
                    idx = col_map.get(col)
                    if idx is None or idx >= len(row):
                        return None
                    return row[idx]

                party = str(_get("party") or "").strip()
                bill_no = str(_get("bill_no") or "").strip()
                if not party or not bill_no:
                    issues.append(ParseIssue("error", "MISSING_REQUIRED_FIELD", f"{side.title()} row requires Party and Bill no.", sheet_name, r_no))
                    continue

                if len(party) > 160 or len(bill_no) > 80:
                    issues.append(ParseIssue("error", "FIELD_LENGTH_EXCEEDED", "Party or Bill no exceeds allowed length.", sheet_name, r_no))
                    continue

                dup_key = (party.casefold(), bill_no.casefold())
                if dup_key in seen_keys:
                    issues.append(ParseIssue("error", "DUPLICATE_ROW", f"Duplicate {side} entry for bill '{bill_no}'.", sheet_name, r_no))
                    continue
                seen_keys.add(dup_key)

                # FI-R08: Strict row-level currency check if column is present.
                row_currency = str(_get("currency") or "").strip().upper()
                if row_currency and row_currency != "INR":
                    issues.append(
                        ParseIssue(
                            "error",
                            "UNSUPPORTED_CURRENCY",
                            f"Row currency '{row_currency}' is not supported. Only INR is accepted in MVP contract v1.0.",
                            sheet_name,
                            r_no,
                            "currency",
                        )
                    )
                    continue

                # FI-R04: Explicit allowlist for non-blank transaction types (CD-05).
                txn_type_raw = str(_get("transaction_type") or "").strip()
                if txn_type_raw:
                    txn_norm = _norm(txn_type_raw)
                    if txn_norm not in _ALLOWED_TXN_TYPES:
                        issues.append(
                            ParseIssue(
                                "error",
                                "UNSUPPORTED_TRANSACTION_TYPE",
                                f"Transaction type '{txn_type_raw}' is not supported by MVP contract v1.0. Only ordinary invoices/bills are accepted.",
                                sheet_name,
                                r_no,
                                "transaction_type",
                            )
                        )
                        continue

                bill_date = _parse_date(_get("bill_date"), field_name="bill_date", sheet=sheet_name, row_no=r_no, required=True, issues=issues)
                if bill_date is not None and as_of_date is not None and bill_date > as_of_date:
                    issues.append(ParseIssue("error", "BILL_DATE_AFTER_AS_OF", "Bill date cannot be after the reporting as-of date.", sheet_name, r_no, "bill_date"))

                due_date = _parse_date(_get("due_date"), field_name="due_date", sheet=sheet_name, row_no=r_no, required=False, issues=issues)
                pending, raw_amt = _parse_money(_get("pending_amount"), field_name="pending_amount", sheet=sheet_name, row_no=r_no, side=side, required=True, issues=issues)
                orig, _ = _parse_money(_get("original_amount"), field_name="original_amount", sheet=sheet_name, row_no=r_no, side=side, required=False, issues=issues) if "original_amount" in col_map else (None, None)
                paid, _ = _parse_money(_get("paid_amount"), field_name="paid_amount", sheet=sheet_name, row_no=r_no, side=side, required=False, issues=issues) if "paid_amount" in col_map else (None, None)

                if (orig is None) != (paid is None):
                    issues.append(ParseIssue("error", "INCOMPLETE_ORIGINAL_PAID_PAIR", "Original amount and Paid amount must be provided as a pair.", sheet_name, r_no))
                elif orig is not None and paid is not None and pending is not None:
                    if orig - paid != pending:
                        issues.append(ParseIssue("error", "AMOUNT_ARITHMETIC_MISMATCH", "Original amount minus Paid amount must equal Pending amount.", sheet_name, r_no))

                if bill_date is None or pending is None:
                    continue

                due_status = "known" if due_date is not None else "unknown"
                if due_status == "unknown":
                    unknown_due_counts[side] += 1
                    unknown_due_totals[side] += pending

                side_totals[side] += pending
                if side_totals[side] > _MAX_MONEY:
                    issues.append(
                        ParseIssue(
                            "error",
                            "AGGREGATE_AMOUNT_OUT_OF_RANGE",
                            f"{side.title()} aggregate total exceeds maximum NUMERIC(18,2) precision.",
                            sheet_name,
                            r_no,
                            "pending_amount",
                        )
                    )
                    side_totals[side] -= pending
                    continue
                side_counts[side] += 1
                items.append(
                    {
                        "side": side,
                        "party": party,
                        "bill_no": bill_no,
                        "bill_date": bill_date.isoformat(),
                        "due_date": due_date.isoformat() if due_date else None,
                        "due_date_status": due_status,
                        "pending_amount": f"{pending:.2f}",
                        "original_amount": f"{orig:.2f}" if orig is not None else None,
                        "paid_amount": f"{paid:.2f}" if paid is not None else None,
                        "source_sheet": sheet_name,
                        "source_row": r_no,
                        "raw_amount_text": raw_amt,
                    }
                )

        # C-01 warnings for unknown due dates.
        for side in ("receivables", "payables"):
            if unknown_due_counts[side] > 0:
                issues.append(
                    ParseIssue(
                        "warning",
                        "DUE_DATE_UNKNOWN",
                        f"{unknown_due_counts[side]} {side} item(s) have no due date and are classified as Due Date Unknown (excluded from confirmed overdue totals).",
                        matched_sheets[side],
                        None,
                        "due_date",
                    )
                )

        # C-02 reconciliation check per side.
        ar_recon = _reconcile_side("receivables", side_totals["receivables"], ar_control, issues)
        ap_recon = _reconcile_side("payables", side_totals["payables"], ap_control, issues)

        has_error = any(i.severity == "error" for i in issues)
        summary_out = {
            "company_id": company_id or None,
            "company_name": company_name or None,
            "as_of_date": as_of_date.isoformat() if as_of_date else None,
            "financial_year_start": fy_start.isoformat() if fy_start else None,
            "currency": currency_raw if currency_raw == "INR" else None,
            "cash_and_bank": f"{cash_and_bank:.2f}" if cash_and_bank is not None else None,
            "income_fytd": f"{income_fytd:.2f}" if income_fytd is not None else None,
            "expense_fytd": f"{expense_fytd:.2f}" if expense_fytd is not None else None,
            "gst_payable": f"{gst_payable:.2f}" if gst_payable is not None else None,
            "gst_registration_type": gst_reg if gst_reg in _GST_REG_TYPES else None,
            "ar_control_total": f"{ar_control:.2f}" if ar_control is not None else None,
            "ap_control_total": f"{ap_control:.2f}" if ap_control is not None else None,
            "ar_detail_total": f"{side_totals['receivables']:.2f}",
            "ap_detail_total": f"{side_totals['payables']:.2f}",
            "ar_reconciliation_status": ar_recon,
            "ap_reconciliation_status": ap_recon,
            "ar_item_count": side_counts["receivables"],
            "ap_item_count": side_counts["payables"],
            "ar_due_date_unknown_count": unknown_due_counts["receivables"],
            "ar_due_date_unknown_total": f"{unknown_due_totals['receivables']:.2f}",
            "ap_due_date_unknown_count": unknown_due_counts["payables"],
            "ap_due_date_unknown_total": f"{unknown_due_totals['payables']:.2f}",
            "summary_lineage": summary_lineage,
        }

        return ParseResult(
            status="rejected" if has_error else "accepted",
            summary=summary_out,
            items=[] if has_error else items,
            issues=issues,
        )
    except WorkbookSecurityError as exc:
        _check_deadline_result = exc
        return ParseResult(
            status="rejected",
            summary={"ar_reconciliation_status": "not_evaluated", "ap_reconciliation_status": "not_evaluated"},
            issues=[ParseIssue("error", exc.code, exc.message)],
        )
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass
