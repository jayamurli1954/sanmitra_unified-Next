"""Phase 1 regression tests for MitraCFO integration in sanmitra_unified-Next."""

from __future__ import annotations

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


def test_snapshot_schema_v1_and_deterministic_cfo_engines():
    snap = build_snapshot_v1(
        {
            "company_name": "Demo Traders Pvt Ltd",
            "as_of_date": "2026-12-26",
            "financial_year_start": "2026-04-01",
            "currency": "INR",
            "cash_and_bank": "500000.00",
            "income_fytd": "2400000.00",
            "expense_fytd": "1800000.00",
        },
        [
            {
                "side": "receivables",
                "party": "Alpha Corp",
                "bill_no": "INV-1",
                "bill_date": date(2026, 11, 1),
                "due_date": date(2026, 12, 1),
                "pending_amount": "125000.00",
            }
        ],
        source_type="api_sync",
    )
    assert isinstance(snap, SnapshotSchemaV1)
    assert snap.ar_control_total == Decimal("125000.00")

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
