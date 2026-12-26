"""Pure deterministic CFO-07 (Cost & CVP Profitability) & CFO-08 (Make-or-Buy Decision Support) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Deterministic Decimal arithmetic; unrounded intermediates, 2-dp display rounding.
- Break-even returns None with explicit reason when unit contribution margin <= 0 or price <= 0.
- Analytical decision support only (A1-A3); binding strategic commitments require human A4 approval.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

COST_STRATEGY_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0.00")
_ONE_HUNDRED = Decimal("100")


def compute_cvp_analysis(
    *,
    selling_price_per_unit: Decimal,
    variable_cost_per_unit: Decimal,
    fixed_costs: Decimal,
    units_sold: Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("selling_price_per_unit", selling_price_per_unit),
        ("variable_cost_per_unit", variable_cost_per_unit),
        ("fixed_costs", fixed_costs),
        ("units_sold", units_sold),
    ):
        if val is not None and not val.is_finite():
            raise ValueError(f"{label} must be finite.")
    if selling_price_per_unit < _ZERO:
        raise ValueError("selling_price_per_unit cannot be negative.")
    if variable_cost_per_unit < _ZERO:
        raise ValueError("variable_cost_per_unit cannot be negative.")
    if fixed_costs < _ZERO:
        raise ValueError("fixed_costs cannot be negative.")
    if units_sold is not None and units_sold < _ZERO:
        raise ValueError("units_sold cannot be negative.")

    unit_cm = selling_price_per_unit - variable_cost_per_unit

    if selling_price_per_unit > _ZERO:
        cm_ratio_raw = unit_cm / selling_price_per_unit
        cm_ratio_pct: str | None = dec2(cm_ratio_raw * _ONE_HUNDRED)
        cm_ratio_reason = None
    else:
        cm_ratio_raw = None
        cm_ratio_pct = None
        cm_ratio_reason = "Selling price must be positive to compute contribution margin ratio."

    if unit_cm > _ZERO:
        be_units_exact = fixed_costs / unit_cm
        be_units_rounded_up = int(be_units_exact.to_integral_value(rounding=ROUND_CEILING))
        be_revenue = be_units_exact * selling_price_per_unit
        be_reason = None
    else:
        be_units_exact = None
        be_units_rounded_up = None
        be_revenue = None
        be_reason = "Unit contribution margin must be positive to reach break-even."

    actuals: dict[str, Any] | None = None
    if units_sold is not None:
        total_rev = selling_price_per_unit * units_sold
        total_vc = variable_cost_per_unit * units_sold
        total_cm = unit_cm * units_sold
        op_profit = total_cm - fixed_costs
        mos_units: str | None = None
        mos_pct: str | None = None
        if be_units_exact is not None:
            mos_raw = units_sold - be_units_exact
            mos_units = dec2(mos_raw)
            if units_sold > _ZERO:
                mos_pct = dec2((mos_raw / units_sold) * _ONE_HUNDRED)
        actuals = {
            "units_sold": dec2(units_sold),
            "total_revenue": dec2(total_rev),
            "total_variable_cost": dec2(total_vc),
            "total_contribution": dec2(total_cm),
            "operating_profit": dec2(op_profit),
            "margin_of_safety_units": mos_units,
            "margin_of_safety_pct": mos_pct,
        }

    return {
        "engine_version": COST_STRATEGY_ENGINE_VERSION,
        "currency": currency,
        "unit_economics": {
            "selling_price_per_unit": dec2(selling_price_per_unit),
            "variable_cost_per_unit": dec2(variable_cost_per_unit),
            "unit_contribution_margin": dec2(unit_cm),
            "contribution_margin_ratio_pct": cm_ratio_pct,
            "contribution_margin_ratio_reason": cm_ratio_reason,
        },
        "break_even": {
            "fixed_costs": dec2(fixed_costs),
            "break_even_units_ceiling": be_units_rounded_up,
            "break_even_units_exact": dec2(be_units_exact) if be_units_exact is not None else None,
            "break_even_revenue": dec2(be_revenue) if be_revenue is not None else None,
            "reason": be_reason,
        },
        "actual_volume_summary": actuals,
        "disclosure": (
            "CVP analysis assumes constant unit price, variable cost, and fixed cost across the relevant "
            "range. Break-even units are rounded up to the next whole unit for conservative planning."
        ),
    }


def compute_make_or_buy(
    *,
    volume_units: Decimal,
    make_fixed_cost: Decimal,
    make_variable_cost_per_unit: Decimal,
    buy_unit_price: Decimal,
    make_opportunity_cost: Decimal = _ZERO,
    buy_fixed_setup_cost: Decimal = _ZERO,
    avoidable_fixed_cost: Decimal = _ZERO,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("volume_units", volume_units),
        ("make_fixed_cost", make_fixed_cost),
        ("make_variable_cost_per_unit", make_variable_cost_per_unit),
        ("buy_unit_price", buy_unit_price),
        ("make_opportunity_cost", make_opportunity_cost),
        ("buy_fixed_setup_cost", buy_fixed_setup_cost),
        ("avoidable_fixed_cost", avoidable_fixed_cost),
    ):
        if not val.is_finite():
            raise ValueError(f"{label} must be finite.")
        if val < _ZERO:
            raise ValueError(f"{label} cannot be negative.")
    if volume_units <= _ZERO:
        raise ValueError("volume_units must be positive.")
    if avoidable_fixed_cost > make_fixed_cost:
        raise ValueError("avoidable_fixed_cost cannot exceed make_fixed_cost.")

    total_make = make_fixed_cost + (make_variable_cost_per_unit * volume_units) + make_opportunity_cost
    unavoidable_fixed = make_fixed_cost - avoidable_fixed_cost
    total_buy = buy_fixed_setup_cost + (buy_unit_price * volume_units) + unavoidable_fixed
    net_savings_buying = total_make - total_buy

    if net_savings_buying > _ZERO:
        recommended = "buy"
    elif net_savings_buying < _ZERO:
        recommended = "make"
    else:
        recommended = "indifferent"

    # Indifference volume V where:
    # unavoidable_fixed + buy_fixed_setup + buy_unit*V = make_fixed + make_opp + make_var*V
    # => V = (avoidable_fixed + make_opp - buy_fixed_setup) / (buy_unit - make_var)
    unit_diff = buy_unit_price - make_variable_cost_per_unit
    fixed_diff = avoidable_fixed_cost + make_opportunity_cost - buy_fixed_setup_cost
    indifference_volume: str | None = None
    indifference_reason: str | None = None
    if unit_diff == _ZERO:
        indifference_reason = "Unit costs are identical; no unique volume crossover exists."
    else:
        v_cross = fixed_diff / unit_diff
        if v_cross >= _ZERO:
            indifference_volume = dec2(v_cross)
        else:
            indifference_reason = "Crossover volume is negative under supplied cost structure."

    return {
        "engine_version": COST_STRATEGY_ENGINE_VERSION,
        "currency": currency,
        "volume_units": dec2(volume_units),
        "make_option": {
            "fixed_cost": dec2(make_fixed_cost),
            "variable_cost_total": dec2(make_variable_cost_per_unit * volume_units),
            "opportunity_cost": dec2(make_opportunity_cost),
            "total_cost": dec2(total_make),
            "effective_unit_cost": dec2(total_make / volume_units),
        },
        "buy_option": {
            "purchase_cost_total": dec2(buy_unit_price * volume_units),
            "fixed_setup_cost": dec2(buy_fixed_setup_cost),
            "unavoidable_fixed_cost_retained": dec2(unavoidable_fixed),
            "total_cost": dec2(total_buy),
            "effective_unit_cost": dec2(total_buy / volume_units),
        },
        "comparison": {
            "indicated_option": recommended,
            "net_advantage_amount": dec2(abs(net_savings_buying)),
            "net_savings_if_buying": dec2(net_savings_buying),
            "indifference_volume_units": indifference_volume,
            "indifference_reason": indifference_reason,
        },
        "disclosure": (
            "Analytical decision support only (A1-A3). Qualitative factors (quality, supply continuity, "
            "lead times, and legal terms) must be assessed separately. Final decisions require human A4 approval."
        ),
    }
