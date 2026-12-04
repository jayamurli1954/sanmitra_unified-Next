"""MitraBooks source adapter: live ledger → canonical Business Snapshot.

Read-only. Uses the same service interfaces as the rest of OfficeMitra
(``get_business_dashboard``, ``allocation_service.list_open_items``,
``get_gst_profile``) — never raw table access, never ledger writes.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.db.mongo import get_collection
from app.modules.office_ai.connectors.base import tenant_has_module
from app.modules.office_ai.connectors.mitrabooks_connector import MIS_LEDGER_APP_KEY

SOURCE_KEY = "mitrabooks"
SOURCE_LABEL = "MitraBooks (live)"


def is_available(tenant: dict[str, Any]) -> bool:
    return tenant_has_module(tenant, "business") or tenant_has_module(tenant, "accounting")


def _open_items_to_rows(items: list[dict], names: dict[str, str]) -> list[dict]:
    return [
        {
            "party": names.get(it.get("party_id")) or it.get("party_id") or "",
            "document_no": it.get("open_item_number") or "",
            "document_date": it.get("item_date"),
            "due_date": it.get("due_date"),
            "outstanding": it.get("outstanding"),
        }
        for it in items
    ]


async def build_raw_snapshot(
    *,
    tenant_id: str,
    session,
    as_of: date,
    accounting_entity_id: str = "primary",
) -> dict[str, Any]:
    from app.accounting.reports import get_business_dashboard
    from app.modules.business import allocation_service
    from app.modules.business.services.invoice_settings import get_gst_profile

    app_key = MIS_LEDGER_APP_KEY
    dashboard = await get_business_dashboard(
        session, tenant_id=tenant_id, app_key=app_key,
        accounting_entity_id=accounting_entity_id, as_of=as_of,
    )
    receivable = await allocation_service.list_open_items(
        tenant_id=tenant_id, app_key=app_key, accounting_entity_id=accounting_entity_id,
        kind="receivable", as_of=as_of,
    )
    payable = await allocation_service.list_open_items(
        tenant_id=tenant_id, app_key=app_key, accounting_entity_id=accounting_entity_id,
        kind="payable", as_of=as_of,
    )
    parties = await get_collection(allocation_service.PARTIES_COLLECTION).find(
        {"tenant_id": tenant_id, "app_key": app_key, "accounting_entity_id": accounting_entity_id},
        {"party_id": 1, "party_name": 1},
    ).to_list(length=5000)
    names = {p.get("party_id"): p.get("party_name") for p in parties}

    try:
        profile = await get_gst_profile(
            tenant_id=tenant_id, app_key=app_key, accounting_entity_id=accounting_entity_id,
        )
        reg_type = profile.get("registration_type")
    except Exception:
        reg_type = None

    return {
        "source": SOURCE_KEY,
        "source_label": SOURCE_LABEL,
        "as_of": as_of.isoformat(),
        "financial_year_start": dashboard.get("financial_year_start"),
        "cash_and_bank": dashboard.get("cash_and_bank"),
        "income_fytd": (dashboard.get("income") or {}).get("fytd"),
        "expense_fytd": (dashboard.get("expenses") or {}).get("fytd"),
        "gst_payable": (dashboard.get("gst") or {}).get("payable"),
        "gst_registration_type": reg_type if reg_type in {"regular", "composition"} else None,
        "receivables": _open_items_to_rows(receivable.get("items") or [], names),
        "payables": _open_items_to_rows(payable.get("items") or [], names),
    }
