"""Phase 1 regression tests for MitraCFO integration in sanmitra_unified-Next."""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal

from app.core.billing.pricing import (
    get_mitracfo_pricing_for_tenant,
    get_product_pricing,
)
from app.core.modules.registry import (
    APP_KEY_TO_ORG_TYPE,
    MODULE_API_PREFIXES,
    require_module_access,
)
from app.modules.mitra_cfo.engine.capex_corpfina import compute_capex_appraisal
from app.modules.mitra_cfo.engine.cost_strategy import compute_cvp_analysis
from app.modules.mitra_cfo.engine.planning_performance import simulate_runway
from app.modules.mitra_cfo.engine.risk_growth import ExposureItem, compute_concentration_hhi
from app.modules.mitra_cfo.ingestion.schemas import SnapshotSchemaV1, build_snapshot_v1


def test_mitracfo_module_registry_and_app_key():
    assert APP_KEY_TO_ORG_TYPE["mitracfo"] == "BUSINESS"
    assert MODULE_API_PREFIXES["mitra_cfo"] == "/api/v1/cfo"
    definition = require_module_access(
        module_key="mitra_cfo",
        organization_type="BUSINESS",
        enabled_modules=["business", "accounting", "mitra_cfo"],
        app_key="mitracfo",
    )
    assert definition.module_key == "mitra_cfo"


def test_mitracfo_pricing_and_cross_product_subsidy():
    standalone = get_product_pricing("mitracfo")
    assert standalone["app_key"] == "mitracfo"
    assert standalone["plans"][1]["cycles"][0]["price_paise"] == 49900  # Rs. 499/mo

    no_sub = get_mitracfo_pricing_for_tenant([])
    assert no_sub["subsidy_applied"] is False
    assert no_sub["plans"][1]["cycles"][0]["price_paise"] == 49900

    with_sub = get_mitracfo_pricing_for_tenant(["mitrabooks"])
    assert with_sub["subsidy_applied"] is True
    assert with_sub["plans"][0]["cycles"][0]["price_paise"] == 24900  # Rs. 249/mo (50% off)


_DEMO_SUMMARY = {
    "company_name": "Demo Traders Pvt Ltd",
    "as_of_date": "2026-12-26",
    "financial_year_start": "2026-04-01",
    "currency": "INR",
    "cash_and_bank": "500000.00",
    "income_fytd": "2400000.00",
    "expense_fytd": "1800000.00",
}

_DEMO_AR_ITEM = {
    "side": "receivables",
    "party": "Alpha Corp",
    "bill_no": "INV-1",
    "bill_date": date(2026, 11, 1),
    "due_date": date(2026, 12, 1),
    "pending_amount": "125000.00",
}


def test_snapshot_schema_v1_passes_through_declared_control_totals():
    snap = build_snapshot_v1(
        {**_DEMO_SUMMARY, "ar_control_total": "125000.00", "ap_control_total": "80000.00"},
        [_DEMO_AR_ITEM],
        source_type="api_sync",
    )
    assert isinstance(snap, SnapshotSchemaV1)
    assert len(snap.ar_aging) == 1
    assert snap.ar_control_total == Decimal("125000.00")
    assert snap.ap_control_total == Decimal("80000.00")


def test_snapshot_schema_v1_never_derives_control_totals_from_detail_rows():
    # A control total is an independent figure declared by the source (for example
    # the ledger control-account balance). Computing it from the same detail rows
    # would make every reconciliation pass by construction, so a missing control
    # total must stay None instead of being filled in.
    snap = build_snapshot_v1(_DEMO_SUMMARY, [_DEMO_AR_ITEM], source_type="api_sync")
    assert isinstance(snap, SnapshotSchemaV1)
    assert snap.ar_control_total is None
    assert snap.ap_control_total is None


def test_deterministic_cfo_engines():
    sim = simulate_runway(
        current_cash=Decimal("500000"),
        monthly_revenue=Decimal("200000"),
        monthly_opex=Decimal("150000"),
        horizon_months=6,
    )
    assert sim["stateless"] is True
    assert "baseline" in sim and "simulated" in sim

    cvp = compute_cvp_analysis(
        selling_price_per_unit=Decimal("100"),
        variable_cost_per_unit=Decimal("60"),
        fixed_costs=Decimal("40000"),
    )
    assert "break_even" in cvp and "unit_economics" in cvp

    capex = compute_capex_appraisal(
        initial_outlay=Decimal("100000"),
        cash_flows=[Decimal("60000"), Decimal("60000")],
        discount_rate_pct=Decimal("10"),
    )
    assert "metrics" in capex and "schedule" in capex

    hhi = compute_concentration_hhi([ExposureItem(counterparty="Alpha", amount=Decimal("100"))])
    assert "hhi" in hhi or "concentration" in hhi or "exposures" in hhi or len(hhi) > 0


def test_erp_sync_maps_dashboard_open_items_and_independent_control_totals(monkeypatch):
    from app.modules.mitra_cfo import erp_sync

    async def fake_dashboard(session, *, tenant_id, app_key, accounting_entity_id="primary", as_of=None):
        return {
            "as_of": as_of.isoformat(),
            "financial_year_start": "2026-04-01",
            "cash_and_bank": "500000.00",
            "income": {"fytd": "2400000.00", "current_month": "300000.00", "ytd_growth": 5.0},
            "expenses": {"fytd": "1800000.00"},
            "receivables": "150000.00",  # intentionally differs from open-item sum 125000.00
            "payables": "80000.00",
            "gst": {"payable": "42000.00", "status": "Due"},
        }

    async def fake_list_open_items(*, tenant_id, app_key, accounting_entity_id, kind, as_of=None, **kwargs):
        if kind == "receivable":
            return {
                "items": [
                    {
                        "open_item_id": "inv-1",
                        "open_item_number": "INV-2026-001",
                        "party_id": "cust-1",
                        "item_date": "2026-11-01",
                        "due_date": "2026-12-01",
                        "total": "150000.00",
                        "allocated": "25000.00",
                        "outstanding": "125000.00",
                    }
                ]
            }
        return {
            "items": [
                {
                    "open_item_id": "bill-1",
                    "open_item_number": "BILL-99",
                    "party_id": "vend-1",
                    "item_date": "2026-11-10",
                    "due_date": "2026-12-10",
                    "total": "80000.00",
                    "allocated": "0.00",
                    "outstanding": "80000.00",
                    "is_msme": True,
                }
            ]
        }

    async def fake_party_names(**kwargs):
        return {"cust-1": "Alpha Corp", "vend-1": "Beta Supplies"}

    monkeypatch.setattr(erp_sync, "get_business_dashboard", fake_dashboard)
    monkeypatch.setattr(erp_sync.allocation_service, "list_open_items", fake_list_open_items)
    monkeypatch.setattr(erp_sync, "_load_party_names", fake_party_names)

    snap = asyncio.run(
        erp_sync.build_snapshot_from_erp(
            object(),
            tenant_id="tenant-1",
            app_key="mitracfo",
            company_name="Demo Traders Pvt Ltd",
            as_of=date(2026, 12, 26),
        )
    )
    assert snap.cash_and_bank == Decimal("500000.00")
    assert snap.income_fytd == Decimal("2400000.00")
    assert snap.expense_fytd == Decimal("1800000.00")
    assert snap.gst_summary is not None
    assert snap.gst_summary.gst_payable == Decimal("42000.00")
    # Control totals come from dashboard GL balances, not summed detail rows.
    assert snap.ar_control_total == Decimal("150000.00")
    assert snap.ap_control_total == Decimal("80000.00")
    assert len(snap.ar_aging) == 1
    assert snap.ar_aging[0].party == "Alpha Corp"
    assert snap.ar_aging[0].bill_no == "INV-2026-001"
    assert snap.ar_aging[0].pending_amount == Decimal("125000.00")
    assert snap.ar_aging[0].original_amount == Decimal("150000.00")
    assert snap.ar_aging[0].paid_amount == Decimal("25000.00")
    assert len(snap.ap_aging) == 1
    assert snap.ap_aging[0].party == "Beta Supplies"
    assert snap.ap_aging[0].is_msme is True


def test_erp_sync_leaves_missing_control_totals_as_none_and_uses_ist_date(monkeypatch):
    from datetime import datetime, timezone

    from app.modules.mitra_cfo import erp_sync

    class FakeDatetime:
        @classmethod
        def now(cls, tz=None):
            utc_dt = datetime(2026, 12, 26, 20, 0, 0, tzinfo=timezone.utc)  # 2026-12-27 01:30 IST
            return utc_dt.astimezone(tz) if tz is not None else utc_dt.replace(tzinfo=None)

    async def fake_dashboard(session, *, tenant_id, app_key, accounting_entity_id="primary", as_of=None):
        return {"as_of": as_of.isoformat(), "cash_and_bank": "10000.00"}

    async def fake_list_open_items(*, kind, **kwargs):
        if kind == "receivable":
            return {
                "items": [
                    {
                        "open_item_number": "INV-1",
                        "party_id": "cust-1",
                        "item_date": "2026-12-01",
                        "outstanding": "5000.00",
                    }
                ]
            }
        return {"items": []}

    async def fake_party_names(**kwargs):
        return {}

    monkeypatch.setattr(erp_sync, "datetime", FakeDatetime)
    monkeypatch.setattr(erp_sync, "get_business_dashboard", fake_dashboard)
    monkeypatch.setattr(erp_sync.allocation_service, "list_open_items", fake_list_open_items)
    monkeypatch.setattr(erp_sync, "_load_party_names", fake_party_names)

    snap = asyncio.run(
        erp_sync.build_snapshot_from_erp(
            object(),
            tenant_id="tenant-1",
            app_key="mitracfo",
            company_name="Demo Traders Pvt Ltd",
        )
    )
    assert snap.as_of_date == date(2026, 12, 27)
    assert len(snap.ar_aging) == 1
    assert snap.ar_control_total is None
    assert snap.ap_control_total is None
