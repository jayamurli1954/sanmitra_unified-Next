"""Pydantic schemas for Phase 3C financial ingestion APIs."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SnapshotSourceType = Literal["manual_xlsx", "csv_import", "api_sync"]


def _coerce_exact_decimal(value: Any) -> Decimal:
    """Coerce int, str, or Decimal into finite Decimal without binary float drift."""
    if isinstance(value, bool):
        raise ValueError("Boolean is not a valid decimal value.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Decimal value must be finite.")
        return value
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Invalid decimal value.") from exc
    if not dec.is_finite():
        raise ValueError("Decimal value must be finite.")
    return dec


ExactDecimal = Annotated[Decimal, BeforeValidator(_coerce_exact_decimal)]


class ArAgingItemSchemaV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party: str = Field(min_length=1, max_length=200)
    bill_no: str = Field(min_length=1, max_length=100)
    bill_date: date
    due_date: date | None = None
    due_date_status: Literal["known", "unknown"] = "known"
    pending_amount: ExactDecimal
    original_amount: ExactDecimal | None = None
    paid_amount: ExactDecimal | None = None
    source_sheet: str | None = Field(default=None, max_length=64)
    source_row: int | None = None


_TRUE_TEXT = {"y", "yes", "true", "1"}
_FALSE_TEXT = {"n", "no", "false", "0"}


def parse_optional_bool(value: Any) -> bool | None:
    """Return True/False when a source declares a value, None when it is unknown.

    Blank, missing or unrecognised values are unknown. They are never silently
    treated as False, because "not declared" and "declared no" are different facts.
    """
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE_TEXT:
        return True
    if text in _FALSE_TEXT:
        return False
    return None


class ApAgingItemSchemaV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    party: str = Field(min_length=1, max_length=200)
    bill_no: str = Field(min_length=1, max_length=100)
    bill_date: date
    due_date: date | None = None
    pending_amount: ExactDecimal
    # True/False only when the source declares it; None means MSME status is unknown.
    is_msme: bool | None = None


class GstSummarySchemaV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filing_period: str | None = Field(default=None, max_length=32)
    gstr1_taxable_value: ExactDecimal | None = None
    gstr2b_itc_available: ExactDecimal | None = None
    gst_payable: ExactDecimal | None = None


class SnapshotSchemaV1(BaseModel):
    """Canonical frozen ingestion contract shared by .xlsx, CSV, and API sync."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["v1"] = "v1"
    source_type: SnapshotSourceType = "manual_xlsx"
    company_id: str | None = Field(default=None, max_length=120)
    company_name: str = Field(min_length=1, max_length=200)
    as_of_date: date
    financial_year_start: date
    currency: str = Field(default="INR", min_length=3, max_length=8)
    cash_and_bank: ExactDecimal | None = None
    income_fytd: ExactDecimal | None = None
    expense_fytd: ExactDecimal | None = None
    ar_control_total: ExactDecimal | None = None
    ap_control_total: ExactDecimal | None = None
    gst_registration_type: str | None = Field(default=None, max_length=60)
    ar_aging: list[ArAgingItemSchemaV1] = Field(default_factory=list)
    ap_aging: list[ApAgingItemSchemaV1] = Field(default_factory=list)
    gst_summary: GstSummarySchemaV1 | None = None


def build_snapshot_v1(
    summary: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    source_type: SnapshotSourceType = "manual_xlsx",
) -> SnapshotSchemaV1:
    """Construct and validate a canonical SnapshotSchemaV1 from parsed ingestion output."""
    ar_aging: list[ArAgingItemSchemaV1] = []
    ap_aging: list[ApAgingItemSchemaV1] = []
    for item in items:
        side = item.get("side")
        if side == "receivables":
            ar_aging.append(
                ArAgingItemSchemaV1(
                    party=item["party"],
                    bill_no=item["bill_no"],
                    bill_date=date.fromisoformat(item["bill_date"]) if isinstance(item["bill_date"], str) else item["bill_date"],
                    due_date=(
                        date.fromisoformat(item["due_date"])
                        if isinstance(item.get("due_date"), str)
                        else item.get("due_date")
                    ),
                    due_date_status=item.get("due_date_status") or ("known" if item.get("due_date") else "unknown"),
                    pending_amount=item["pending_amount"],
                    original_amount=item.get("original_amount"),
                    paid_amount=item.get("paid_amount"),
                    source_sheet=item.get("source_sheet"),
                    source_row=item.get("source_row"),
                )
            )
        elif side == "payables":
            ap_aging.append(
                ApAgingItemSchemaV1(
                    party=item["party"],
                    bill_no=item["bill_no"],
                    bill_date=date.fromisoformat(item["bill_date"]) if isinstance(item["bill_date"], str) else item["bill_date"],
                    due_date=(
                        date.fromisoformat(item["due_date"])
                        if isinstance(item.get("due_date"), str)
                        else item.get("due_date")
                    ),
                    pending_amount=item["pending_amount"],
                    is_msme=parse_optional_bool(item.get("is_msme")),
                )
            )

    raw_as_of = summary.get("as_of_date")
    raw_fy = summary.get("financial_year_start")
    if raw_as_of is None or raw_fy is None:
        raise ValueError("as_of_date and financial_year_start are required to build SnapshotSchemaV1.")

    gst_payable = summary.get("gst_payable")
    gst_summary = GstSummarySchemaV1(gst_payable=gst_payable) if gst_payable is not None else None

    return SnapshotSchemaV1(
        source_type=source_type,
        company_id=summary.get("company_id"),
        company_name=summary.get("company_name") or "",
        as_of_date=date.fromisoformat(raw_as_of) if isinstance(raw_as_of, str) else raw_as_of,
        financial_year_start=date.fromisoformat(raw_fy) if isinstance(raw_fy, str) else raw_fy,
        currency=summary.get("currency") or "INR",
        cash_and_bank=summary.get("cash_and_bank"),
        income_fytd=summary.get("income_fytd"),
        expense_fytd=summary.get("expense_fytd"),
        ar_control_total=summary.get("ar_control_total"),
        ap_control_total=summary.get("ap_control_total"),
        gst_registration_type=summary.get("gst_registration_type"),
        ar_aging=ar_aging,
        ap_aging=ap_aging,
        gst_summary=gst_summary,
    )


class ValidationIssueResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning"]
    code: str
    message: str
    source_sheet: str | None = None
    source_row: int | None = None
    field_name: str | None = None


class FinancialUploadSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_id: UUID
    workspace_id: UUID
    version_number: int
    content_sha256: str
    sanitized_filename: str
    contract_version: str
    parser_version: str
    status: Literal["accepted", "rejected"]
    report_eligible: bool
    is_duplicate: bool = False
    raw_file_retained: bool = False
    company_id: str | None = None
    company_name: str | None = None
    as_of_date: date | None = None
    financial_year_start: date | None = None
    currency: str | None = None
    cash_and_bank: str | None = None
    income_fytd: str | None = None
    expense_fytd: str | None = None
    gst_payable: str | None = None
    gst_registration_type: str | None = None
    ar_control_total: str | None = None
    ap_control_total: str | None = None
    ar_detail_total: str
    ap_detail_total: str
    ar_reconciliation_status: str
    ap_reconciliation_status: str
    ar_item_count: int
    ap_item_count: int
    ar_due_date_unknown_count: int
    ar_due_date_unknown_total: str
    ap_due_date_unknown_count: int
    ap_due_date_unknown_total: str
    uploaded_by_user_id: UUID
    created_at: datetime
    source_type: SnapshotSourceType = "manual_xlsx"
    ingestion_engine_available: bool = True
    cfo_execution_engine_available: bool = False
    ai_narrative_enabled: bool = False
    issues: list[ValidationIssueResponse] = []


class FinancialSnapshotItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    side: Literal["receivables", "payables"]
    party: str
    bill_no: str
    bill_date: date
    due_date: date | None = None
    due_date_status: Literal["known", "unknown"]
    pending_amount: str
    original_amount: str | None = None
    paid_amount: str | None = None
    source_sheet: str
    source_row: int


class FinancialUploadListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    uploads: list[FinancialUploadSummary]
    total: int


class FinancialItemsListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upload_id: UUID
    items: list[FinancialSnapshotItemResponse]
    total: int


def decimal_str(val: Decimal | str | None) -> str | None:
    if val is None:
        return None
    if isinstance(val, Decimal):
        return f"{val:.2f}"
    return f"{Decimal(str(val)):.2f}"
