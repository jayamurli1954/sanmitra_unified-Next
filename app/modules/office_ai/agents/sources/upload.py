"""Spreadsheet source adapter: any accounting software → canonical Business Snapshot.

The universal path for businesses that do not keep books in MitraBooks. Tally,
Busy, Zoho Books, QuickBooks, Marg and plain Excel can all export bills
outstanding to Excel; the business (or its CA) uploads one workbook and every
agent works from it.

Workbook layout (``build_template_workbook`` produces a ready-to-fill copy):

* ``Summary`` sheet — label/value rows: As of date, Cash and bank balance,
  Income FYTD, Expense FYTD, GST payable, Financial year start, GST registration
  type. Labels are matched loosely ("Cash & Bank", "Closing cash", ...).
* ``Receivables`` sheet — one row per open bill: Party, Bill no, Bill date,
  Due date, Pending amount.
* ``Payables`` sheet — same columns.

Column headers and sheet names accept the common synonyms used by Indian
accounting exports (e.g. Tally "Bills Receivable": *Party's Name*, *Ref. No.*,
*Pending Amount*, *Due on*), and the header row may sit below title rows.
Pure parsing (no I/O) so it is easy to unit test.
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook

from app.modules.office_ai.agents.snapshot import SnapshotError, to_decimal

SOURCE_KEY = "upload"

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
_HEADER_SCAN_ROWS = 20

_SHEET_ALIASES = {
    "summary": {"summary", "balances", "overview", "cash", "snapshot"},
    "receivables": {
        "receivables", "receivable", "bills receivable", "debtors", "sundry debtors",
        "ar", "ar aging", "customer outstanding", "outstanding receivables", "sales outstanding",
    },
    "payables": {
        "payables", "payable", "bills payable", "creditors", "sundry creditors",
        "ap", "ap aging", "vendor outstanding", "outstanding payables", "purchase outstanding",
    },
}

_COLUMN_ALIASES = {
    "party": {
        "party", "party name", "party s name", "partys name", "name", "customer", "customer name",
        "vendor", "vendor name", "supplier", "supplier name", "ledger", "ledger name", "account", "contact",
    },
    "document_no": {
        "document no", "doc no", "bill no", "bill number", "invoice no", "invoice number", "invoice",
        "ref no", "ref", "reference", "reference no", "voucher no", "vch no", "number",
    },
    "document_date": {"document date", "doc date", "bill date", "invoice date", "date", "voucher date", "vch date"},
    "due_date": {"due date", "due on", "due", "payment due", "due by"},
    "outstanding": {
        "outstanding", "pending amount", "pending", "balance", "balance due", "amount due", "due amount",
        "closing balance", "outstanding amount", "open amount", "amount",
    },
}

_SUMMARY_ALIASES = {
    "as_of": {"as of", "as on", "as of date", "as on date", "date", "report date", "snapshot date"},
    "cash_and_bank": {
        "cash and bank", "cash bank", "cash and bank balance", "cash bank balance",
        "closing cash", "cash balance", "total cash", "liquid funds",
    },
    "cash": {"cash", "cash in hand", "cash on hand"},
    "bank": {"bank", "bank balance", "bank accounts"},
    "income_fytd": {"income fytd", "income ytd", "sales ytd", "revenue ytd", "total income", "income", "sales"},
    "expense_fytd": {"expense fytd", "expenses fytd", "expense ytd", "expenses ytd", "total expenses", "expenses", "expense"},
    "gst_payable": {"gst payable", "net gst payable", "gst liability", "gst due"},
    "financial_year_start": {"financial year start", "fy start", "year start", "books beginning from"},
    "gst_registration_type": {"gst registration type", "gst type", "registration type", "gst scheme"},
}


def _norm(value: Any) -> str:
    text = str(value or "").strip().lower().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return text


def _match(value: Any, aliases: dict[str, set[str]]) -> str | None:
    key = _norm(value)
    if not key:
        return None
    for canonical, names in aliases.items():
        if key in names:
            return canonical
    return None


def _find_sheet(wb, canonical: str):
    for name in wb.sheetnames:
        if _norm(name) in _SHEET_ALIASES[canonical]:
            return wb[name]
    return None


def _locate_header(rows: list[tuple]) -> tuple[int, dict[int, str]]:
    """Find the header row (may sit under report title rows) and map columns."""
    for idx, row in enumerate(rows[:_HEADER_SCAN_ROWS]):
        mapping: dict[int, str] = {}
        for col, cell in enumerate(row):
            canonical = _match(cell, _COLUMN_ALIASES)
            if canonical and canonical not in mapping.values():
                mapping[col] = canonical
        if "party" in mapping.values() and "outstanding" in mapping.values():
            return idx, mapping
    raise SnapshotError("could not find a header row with a party column and an amount column")


_TOTAL_ROW = re.compile(r"^(grand )?total\b|^sub ?total\b")


def parse_open_items_sheet(ws) -> list[dict[str, Any]]:
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    header_idx, mapping = _locate_header(rows)
    items: list[dict[str, Any]] = []
    for row in rows[header_idx + 1:]:
        record = {field: (row[col] if col < len(row) else None) for col, field in mapping.items()}
        party = str(record.get("party") or "").strip()
        if not party and record.get("outstanding") in (None, ""):
            continue
        if _TOTAL_ROW.match(_norm(party)):
            continue  # skip "Grand Total" footers
        items.append(record)
    return items


def parse_summary_sheet(ws) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for row in ws.iter_rows(values_only=True):
        # Label = first filled cell; value = the cell immediately to its right
        # (a blank value stays blank rather than borrowing a notes column).
        idx = next((i for i, c in enumerate(row) if c not in (None, "")), None)
        if idx is None or idx + 1 >= len(row):
            continue
        key = _match(row[idx], _SUMMARY_ALIASES)
        value = row[idx + 1]
        if key and key not in out and value not in (None, ""):
            out[key] = value
    if "cash_and_bank" not in out and ("cash" in out or "bank" in out):
        total = (to_decimal(out.get("cash"), field="cash") or 0) + (to_decimal(out.get("bank"), field="bank") or 0)
        out["cash_and_bank"] = total
    out.pop("cash", None)
    out.pop("bank", None)
    if "gst_registration_type" in out:
        out["gst_registration_type"] = _norm(out["gst_registration_type"]).split(" ")[0] or None
    return out


def parse_workbook(content: bytes, *, software: str | None = None) -> dict[str, Any]:
    """Parse an uploaded workbook into a raw snapshot (normalise it afterwards)."""
    if not content:
        raise SnapshotError("the uploaded file is empty")
    if len(content) > MAX_UPLOAD_BYTES:
        raise SnapshotError("the uploaded file is larger than 5 MB")
    try:
        wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise SnapshotError("the file is not a readable .xlsx workbook") from exc

    summary_ws = _find_sheet(wb, "summary")
    if summary_ws is None:
        raise SnapshotError("the workbook needs a 'Summary' sheet with the as-of date and cash and bank balance")
    raw = parse_summary_sheet(summary_ws)

    for side in ("receivables", "payables"):
        ws = _find_sheet(wb, side)
        raw[side] = parse_open_items_sheet(ws) if ws is not None else []

    label_software = str(software or "").strip()[:40]
    raw["source"] = SOURCE_KEY
    raw["source_label"] = f"Upload ({label_software})" if label_software else "Spreadsheet upload"
    return raw


def build_template_workbook() -> bytes:
    """A ready-to-fill workbook that ``parse_workbook`` accepts."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Field", "Value", "Notes"])
    ws.append(["As of date", "2026-12-04", "Date the figures below describe (YYYY-MM-DD or DD-MM-YYYY)"])
    ws.append(["Cash and bank balance", 0, "Total of all cash and bank accounts"])
    ws.append(["Income FYTD", "", "Optional: total income this financial year"])
    ws.append(["Expense FYTD", "", "Optional: total expenses this financial year"])
    ws.append(["GST payable", "", "Optional: net GST liability now"])
    ws.append(["Financial year start", "2026-04-01", "Optional"])
    ws.append(["GST registration type", "regular", "regular / composition / unregistered"])
    for title in ("Receivables", "Payables"):
        sheet = wb.create_sheet(title)
        sheet.append(["Party", "Bill no", "Bill date", "Due date", "Pending amount"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
