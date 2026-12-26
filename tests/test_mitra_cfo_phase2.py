"""Phase 2 regression tests for MitraCFO analytics, pricing, compliance, and board pack."""

from __future__ import annotations

from decimal import Decimal

from app.modules.mitra_cfo.engine.capex_corpfina import compute_corporate_finance_summary
from app.modules.mitra_cfo.engine.cost_strategy import compute_make_or_buy
from app.modules.mitra_cfo.engine.risk_growth import (
    LossScenario,
    compute_expected_loss,
    compute_growth_and_value,
)
from app.modules.mitra_cfo.engine.transform_partnering import compute_transformation_roi


def test_phase2_analytics_engines():
    mob = compute_make_or_buy(
        volume_units=Decimal("1000"),
        make_fixed_cost=Decimal("50000"),
        make_variable_cost_per_unit=Decimal("40"),
        buy_unit_price=Decimal("100"),
    )
    assert "make_option" in mob and "buy_option" in mob and "comparison" in mob

    corp = compute_corporate_finance_summary(
        cash_available_for_debt_service=Decimal("150000"),
        principal_due=Decimal("80000"),
        interest_due=Decimal("20000"),
    )
    assert "debt_service" in corp and "wacc" in corp

    roi = compute_transformation_roi(
        baseline_close_days=Decimal("12"),
        target_close_days=Decimal("5"),
        automation_hours_saved_per_month=Decimal("40"),
        hourly_rate=Decimal("1000"),
        implementation_cost=Decimal("120000"),
    )
    assert "close_cycle" in roi and "capacity_and_roi" in roi

    loss = compute_expected_loss(
        [
            LossScenario(scenario="Base", probability=Decimal("0.8"), loss_amount=Decimal("10000")),
            LossScenario(scenario="Stress", probability=Decimal("0.2"), loss_amount=Decimal("50000")),
        ]
    )
    assert loss["expected_loss"] == "18000.00"

    gv = compute_growth_and_value(
        prior_revenue=Decimal("1000000"),
        current_revenue=Decimal("1250000"),
        ebitda=Decimal("250000"),
        ev_ebitda_multiple=Decimal("6"),
    )
    assert "growth_metrics" in gv and "indicative_valuation" in gv
