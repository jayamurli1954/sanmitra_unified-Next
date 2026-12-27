"""Read-only ERP sync adapter: MitraBooks / GruhaMitra / MandirMitra -> SnapshotSchemaV1.

Strictly read-only: reads from accounting dashboard and open AR/AP item services
without ever writing to ERP journals, vouchers, or ledgers.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.service import _financial_year_start, get_business_dashboard
from app.db.mongo import get_collection
from app.modules.business import allocation_service
from app.modules.mitra_cfo.ingestion.schemas import (
    ApAgingItemSchemaV1,
    ArAgingItemSchemaV1,
    GstSummarySchemaV1,
    SnapshotSchemaV1,
    parse_optional_bool,
)

_IST = ZoneInfo("Asia/Kolkata")


def _today_ist() -> date:
    return datetime.now(_IST).date()


def _dec(raw: Any, default: str = "0.00") -> Decimal:
    if raw is None or raw == "":
        return Decimal(default)
    return Decimal(str(raw))


def _opt_dec(raw: Any) -> Decimal | None:
    if raw is None or raw == "":
        return None
    return Decimal(str(raw))


def _extract_fytd(raw: Any) -> Decimal | None:
    if isinstance(raw, dict):
        raw = raw.get("fytd")
    return _opt_dec(raw)


def _parse_date(raw: Any, fallback: date | None = None) -> date | None:
    if raw is None or raw == "":
        return fallback
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    return date.fromisoformat(str(raw)[:10])


async def _load_party_names(
    *,
    tenant_id: str,
    app_key: str,
    accounting_entity_id: str,
) -> dict[str, str]:
    """Best-effort party_id -> party_name lookup from MongoDB."""
    try:
        coll = get_collection(allocation_service.PARTIES_COLLECTION)
        docs = await coll.find(
            {
                "tenant_id": tenant_id,
                "app_key": app_key,
                "accounting_entity_id": accounting_entity_id,
            }
        ).to_list(length=5000)
        return {
            str(d["party_id"]): str(d["party_name"])
            for d in docs
            if d.get("party_id") and d.get("party_name")
        }
    except Exception:
        return {}


async def build_snapshot_from_erp(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    company_name: str,
    accounting_entity_id: str = "primary",
    as_of: date | None = None,
) -> SnapshotSchemaV1:
    """Build a validated SnapshotSchemaV1 read-only from SanMitra's shared accounting engine."""
    target_date = as_of or _today_ist()
    ledger_app_key = "mitrabooks" if app_key in {"mitracfo", "officemitra"} else app_key

    dashboard = await get_business_dashboard(
        session,
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
        as_of=target_date,
    )

    ar_open_raw = await allocation_service.list_open_items(
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
        kind="receivable",
        as_of=target_date,
    )
    ap_open_raw = await allocation_service.list_open_items(
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
        kind="payable",
        as_of=target_date,
    )

    party_names = await _load_party_names(
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
    )

    def _common_row_fields(row: dict[str, Any], idx: int, default_party: str, default_bill: str) -> dict[str, Any] | None:
        pending = _dec(row.get("outstanding") if row.get("outstanding") is not None else row.get("pending_amount"))
        if pending <= 0:
            return None
        bill_dt = _parse_date(row.get("bill_date") or row.get("item_date") or row.get("date"), target_date)
        due_dt = _parse_date(row.get("due_date"))
        party_id = row.get("party_id")
        party_label = (
            row.get("party_name")
            or row.get("party")
            or (party_names.get(str(party_id)) if party_id else None)
            or party_id
            or default_party
        )
        bill_no = row.get("bill_no") or row.get("invoice_no") or row.get("open_item_number") or default_bill
        return {
            "party": str(party_label)[:200],
            "bill_no": str(bill_no)[:100],
            "bill_date": bill_dt or target_date,
            "due_date": due_dt,
            "pending_amount": pending,
        }

    ar_items: list[ArAgingItemSchemaV1] = []
    for idx, row in enumerate((ar_open_raw or {}).get("items") or [], start=1):
        common = _common_row_fields(row, idx, f"Customer {idx}", f"AR-{idx}")
        if common is None:
            continue
        ar_items.append(
            ArAgingItemSchemaV1(
                **common,
                due_date_status="known" if common["due_date"] else "unknown",
                original_amount=_opt_dec(row.get("total")),
                paid_amount=_opt_dec(row.get("allocated")),
                source_sheet="erp_sync",
                source_row=idx,
            )
        )

    ap_items: list[ApAgingItemSchemaV1] = []
    for idx, row in enumerate((ap_open_raw or {}).get("items") or [], start=1):
        common = _common_row_fields(row, idx, f"Vendor {idx}", f"AP-{idx}")
        if common is None:
            continue
        ap_items.append(
            ApAgingItemSchemaV1(
                **common,
                is_msme=parse_optional_bool(row.get("is_msme")),
            )
        )

    fy_start = _financial_year_start(target_date)
    dash = dashboard or {}
    cash_val = _opt_dec(dash.get("cash_and_bank"))
    income_val = _extract_fytd(dash.get("income"))
    expenses_raw = dash.get("expenses") if dash.get("expenses") is not None else dash.get("expense")
    expense_val = _extract_fytd(expenses_raw)

    # Control totals come strictly from the independent GL control accounts,
    # never derived by summing the open-item detail rows.
    ar_total = _opt_dec(dash.get("receivables"))
    ap_total = _opt_dec(dash.get("payables"))

    gst_raw = dash.get("gst")
    gst_payable = _opt_dec(gst_raw.get("payable") if isinstance(gst_raw, dict) else gst_raw)
    gst_summary = GstSummarySchemaV1(gst_payable=gst_payable) if gst_payable is not None else None

    return SnapshotSchemaV1(
        source_type="api_sync",
        company_id=f"{tenant_id}:{accounting_entity_id}",
        company_name=str(company_name or tenant_id)[:200],
        as_of_date=target_date,
        financial_year_start=fy_start,
        currency="INR",
        cash_and_bank=cash_val,
        income_fytd=income_val,
        expense_fytd=expense_val,
        ar_control_total=ar_total,
        ap_control_total=ap_total,
        ar_aging=ar_items,
        ap_aging=ap_items,
        gst_summary=gst_summary,
    )


def snapshot_quality_issues(snapshot: SnapshotSchemaV1) -> list[dict[str, Any]]:
    """Data-quality warnings for an ERP-synced snapshot, stored as validation issues."""
    issues: list[dict[str, Any]] = []
    unknown_msme = sum(1 for item in snapshot.ap_aging if item.is_msme is None)
    if unknown_msme:
        issues.append(
            {
                "severity": "warning",
                "code": "MSME_STATUS_UNKNOWN",
                "sheet_name": "erp_sync",
                "row_number": None,
                "field_name": "is_msme",
                "message": (
                    f"MSME status is not available for {unknown_msme} of "
                    f"{len(snapshot.ap_aging)} supplier bills. It is recorded as unknown, "
                    "not as non-MSME, so MSME payment-deadline (43B(h)) checks cannot rely on it."
                ),
            }
        )
    return issues
