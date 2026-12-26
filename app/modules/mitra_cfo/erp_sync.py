"""Read-only ERP sync adapter: MitraBooks / GruhaMitra / MandirMitra -> SnapshotSchemaV1.

Strictly read-only: reads from accounting dashboard and open AR/AP aging services
without ever writing to ERP journals, vouchers, or ledgers.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.service import _financial_year_start, get_business_dashboard
from app.modules.business import allocation_service
from app.modules.mitra_cfo.ingestion.schemas import (
    ApAgingItemSchemaV1,
    ArAgingItemSchemaV1,
    SnapshotSchemaV1,
)


def _dec(raw: Any, default: str = "0.00") -> Decimal:
    if raw is None or raw == "":
        return Decimal(default)
    return Decimal(str(raw))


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
    target_date = as_of or date.today()
    ledger_app_key = "mitrabooks" if app_key in {"mitracfo", "officemitra"} else app_key

    dashboard = await get_business_dashboard(
        session,
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        as_of=target_date,
    )

    ar_aging_raw = await allocation_service.ar_ap_aging(
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
        kind="receivable",
        as_of=target_date,
    )
    ap_aging_raw = await allocation_service.ar_ap_aging(
        tenant_id=tenant_id,
        app_key=ledger_app_key,
        accounting_entity_id=accounting_entity_id,
        kind="payable",
        as_of=target_date,
    )

    ar_items: list[ArAgingItemSchemaV1] = []
    for idx, row in enumerate((ar_aging_raw or {}).get("items") or [], start=1):
        pending = _dec(row.get("outstanding") or row.get("pending_amount"))
        if pending <= 0:
            continue
        bill_date_raw = row.get("bill_date") or row.get("date") or target_date
        bill_dt = date.fromisoformat(str(bill_date_raw)[:10]) if not isinstance(bill_date_raw, date) else bill_date_raw
        due_raw = row.get("due_date")
        due_dt = date.fromisoformat(str(due_raw)[:10]) if due_raw and not isinstance(due_raw, date) else due_raw
        ar_items.append(
            ArAgingItemSchemaV1(
                party=str(row.get("party_name") or row.get("party") or f"Customer {idx}")[:200],
                bill_no=str(row.get("bill_no") or row.get("invoice_no") or f"AR-{idx}")[:100],
                bill_date=bill_dt,
                due_date=due_dt,
                due_date_status="known" if due_dt else "unknown",
                pending_amount=pending,
                source_sheet="erp_sync",
                source_row=idx,
            )
        )

    ap_items: list[ApAgingItemSchemaV1] = []
    for idx, row in enumerate((ap_aging_raw or {}).get("items") or [], start=1):
        pending = _dec(row.get("outstanding") or row.get("pending_amount"))
        if pending <= 0:
            continue
        bill_date_raw = row.get("bill_date") or row.get("date") or target_date
        bill_dt = date.fromisoformat(str(bill_date_raw)[:10]) if not isinstance(bill_date_raw, date) else bill_date_raw
        due_raw = row.get("due_date")
        due_dt = date.fromisoformat(str(due_raw)[:10]) if due_raw and not isinstance(due_raw, date) else due_raw
        ap_items.append(
            ApAgingItemSchemaV1(
                party=str(row.get("party_name") or row.get("party") or f"Vendor {idx}")[:200],
                bill_no=str(row.get("bill_no") or row.get("invoice_no") or f"AP-{idx}")[:100],
                bill_date=bill_dt,
                due_date=due_dt,
                pending_amount=pending,
                is_msme=bool(row.get("is_msme", False)),
            )
        )

    fy_start = _financial_year_start(target_date)
    cash_val = _dec((dashboard or {}).get("cash_and_bank")) if (dashboard or {}).get("cash_and_bank") is not None else None
    income_val = _dec((dashboard or {}).get("income")) if (dashboard or {}).get("income") is not None else None
    expense_val = _dec((dashboard or {}).get("expense")) if (dashboard or {}).get("expense") is not None else None
    ar_total = sum((x.pending_amount for x in ar_items), Decimal("0.00"))
    ap_total = sum((x.pending_amount for x in ap_items), Decimal("0.00"))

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
    )
