"""Pure deterministic CFO-03 (Planning & Budgeting) & CFO-06 (Performance KPIs) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Deterministic Decimal arithmetic; unrounded intermediates, 2-dp presentation.
- Direction-aware variance (higher_is_better vs lower_is_better) per CFO-18/CFO-03 rules.
- Zero or missing denominators always return None with an explicit reason (never 0 or fake %).
- Missing remaining forecast is never invented; full-year projected values require explicit inputs.
- Missing inventory is never assumed to be zero in Quick Ratio (CFO-06).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

PLANNING_PERFORMANCE_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0.00")
_ONE_HUNDRED = Decimal("100")


def parse_optional_decimal(raw: str | Decimal | None, *, field_name: str) -> Decimal | None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    try:
        val = raw if isinstance(raw, Decimal) else Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{field_name} must be a finite decimal value.") from None
    if not val.is_finite():
        raise ValueError(f"{field_name} must be a finite decimal value.")
    return val


@dataclass(frozen=True)
class BudgetLineInput:
    category: str
    direction: str  # 'higher_is_better' | 'lower_is_better'
    budget_amount: Decimal
    actual_amount: Decimal
    remaining_forecast_amount: Decimal | None = None
    period_label: str = "FYTD"


def _variance_block(
    *,
    budget: Decimal,
    actual: Decimal,
    direction: str,
) -> dict[str, Any]:
    raw_var = actual - budget
    fav_var = raw_var if direction == "higher_is_better" else (budget - actual)
    if fav_var > _ZERO:
        status = "favourable"
    elif fav_var < _ZERO:
        status = "adverse"
    else:
        status = "on_target"

    if budget == _ZERO:
        pct = None
        pct_reason = "Zero budget denominator; percentage variance unavailable."
    else:
        pct_raw = (fav_var / abs(budget)) * _ONE_HUNDRED
        pct = dec2(pct_raw)
        pct_reason = None

    return {
        "raw_variance": dec2(raw_var),
        "favourable_variance": dec2(fav_var),
        "variance_pct": pct,
        "variance_pct_reason": pct_reason,
        "status": status,
    }


def compute_budget_variance(lines: list[BudgetLineInput], *, currency: str = "INR") -> dict[str, Any]:
    if not lines:
        raise ValueError("At least one budget line is required.")

    results: list[dict[str, Any]] = []
    rev_budget = _ZERO
    rev_actual = _ZERO
    rev_proj = _ZERO
    rev_all_have_forecast = True
    rev_count = 0

    exp_budget = _ZERO
    exp_actual = _ZERO
    exp_proj = _ZERO
    exp_all_have_forecast = True
    exp_count = 0

    for line in lines:
        if not line.category.strip():
            raise ValueError("Budget line category cannot be empty.")
        if line.direction not in ("higher_is_better", "lower_is_better"):
            raise ValueError(f"Invalid direction '{line.direction}' for category '{line.category}'.")
        if not line.budget_amount.is_finite() or not line.actual_amount.is_finite():
            raise ValueError("Budget and actual amounts must be finite decimals.")
        if line.remaining_forecast_amount is not None and not line.remaining_forecast_amount.is_finite():
            raise ValueError("Remaining forecast amount must be finite.")

        actual_var = _variance_block(
            budget=line.budget_amount,
            actual=line.actual_amount,
            direction=line.direction,
        )

        projected_full: Decimal | None = None
        projected_var: dict[str, Any] | None = None
        if line.remaining_forecast_amount is not None:
            projected_full = line.actual_amount + line.remaining_forecast_amount
            projected_var = _variance_block(
                budget=line.budget_amount,
                actual=projected_full,
                direction=line.direction,
            )

        if line.direction == "higher_is_better":
            rev_count += 1
            rev_budget += line.budget_amount
            rev_actual += line.actual_amount
            if projected_full is not None:
                rev_proj += projected_full
            else:
                rev_all_have_forecast = False
        else:
            exp_count += 1
            exp_budget += line.budget_amount
            exp_actual += line.actual_amount
            if projected_full is not None:
                exp_proj += projected_full
            else:
                exp_all_have_forecast = False

        results.append(
            {
                "category": line.category.strip(),
                "period_label": line.period_label.strip() or "FYTD",
                "direction": line.direction,
                "budget_amount": dec2(line.budget_amount),
                "actual_amount": dec2(line.actual_amount),
                "remaining_forecast_amount": (
                    dec2(line.remaining_forecast_amount) if line.remaining_forecast_amount is not None else None
                ),
                "projected_full_period": dec2(projected_full) if projected_full is not None else None,
                "actual_vs_budget": actual_var,
                "projected_vs_budget": projected_var,
            }
        )

    net_budget = rev_budget - exp_budget
    net_actual = rev_actual - exp_actual
    all_proj_ok = (rev_count == 0 or rev_all_have_forecast) and (exp_count == 0 or exp_all_have_forecast)
    net_proj = (rev_proj - exp_proj) if (all_proj_ok and (rev_count > 0 or exp_count > 0)) else None

    return {
        "engine_version": PLANNING_PERFORMANCE_ENGINE_VERSION,
        "currency": currency,
        "lines": results,
        "summary": {
            "revenue_budget": dec2(rev_budget),
            "revenue_actual": dec2(rev_actual),
            "revenue_projected": dec2(rev_proj) if (rev_count > 0 and rev_all_have_forecast) else None,
            "expense_budget": dec2(exp_budget),
            "expense_actual": dec2(exp_actual),
            "expense_projected": dec2(exp_proj) if (exp_count > 0 and exp_all_have_forecast) else None,
            "net_surplus_budget": dec2(net_budget),
            "net_surplus_actual": dec2(net_actual),
            "net_surplus_projected": dec2(net_proj) if net_proj is not None else None,
            "net_variance_vs_budget": _variance_block(
                budget=net_budget,
                actual=net_actual,
                direction="higher_is_better",
            ),
        },
        "disclosure": (
            "Favourable variance equals (actual - budget) for higher_is_better lines and "
            "(budget - actual) for lower_is_better lines. Percentage variance is withheld when "
            "the budget denominator is zero. Full-period projections require explicit remaining forecasts."
        ),
    }


def _safe_ratio_pct(num: Decimal | None, den: Decimal | None, num_label: str, den_label: str) -> dict[str, Any]:
    if num is None:
        return {"value": None, "unit": "%", "available": False, "reason": f"{num_label} not supplied."}
    if den is None:
        return {"value": None, "unit": "%", "available": False, "reason": f"{den_label} not supplied."}
    if den <= _ZERO:
        return {"value": None, "unit": "%", "available": False, "reason": f"{den_label} must be positive."}
    return {
        "value": dec2((num / den) * _ONE_HUNDRED),
        "unit": "%",
        "available": True,
        "reason": None,
    }


def _safe_multiple(num: Decimal | None, den: Decimal | None, num_label: str, den_label: str) -> dict[str, Any]:
    if num is None:
        return {"value": None, "unit": "x", "available": False, "reason": f"{num_label} not supplied."}
    if den is None:
        return {"value": None, "unit": "x", "available": False, "reason": f"{den_label} not supplied."}
    if den <= _ZERO:
        return {"value": None, "unit": "x", "available": False, "reason": f"{den_label} must be positive."}
    return {
        "value": dec2(num / den),
        "unit": "x",
        "available": True,
        "reason": None,
    }


def compute_performance_kpis(
    *,
    revenue: Decimal | None = None,
    cogs: Decimal | None = None,
    opex: Decimal | None = None,
    ebitda: Decimal | None = None,
    ebit: Decimal | None = None,
    interest_expense: Decimal | None = None,
    net_profit: Decimal | None = None,
    current_assets: Decimal | None = None,
    inventory: Decimal | None = None,
    current_liabilities: Decimal | None = None,
    total_debt: Decimal | None = None,
    total_equity: Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    gross_profit = (revenue - cogs) if (revenue is not None and cogs is not None) else None
    quick_assets = (current_assets - inventory) if (current_assets is not None and inventory is not None) else None

    return {
        "engine_version": PLANNING_PERFORMANCE_ENGINE_VERSION,
        "currency": currency,
        "kpis": {
            "gross_profit_amount": dec2(gross_profit) if gross_profit is not None else None,
            "gross_margin_pct": _safe_ratio_pct(gross_profit, revenue, "Gross profit (revenue - COGS)", "Revenue"),
            "ebitda_margin_pct": _safe_ratio_pct(ebitda, revenue, "EBITDA", "Revenue"),
            "net_margin_pct": _safe_ratio_pct(net_profit, revenue, "Net profit", "Revenue"),
            "operating_expense_ratio_pct": _safe_ratio_pct(opex, revenue, "Operating expenses", "Revenue"),
            "current_ratio": _safe_multiple(current_assets, current_liabilities, "Current assets", "Current liabilities"),
            "quick_ratio": _safe_multiple(
                quick_assets,
                current_liabilities,
                "Quick assets (current assets - inventory)",
                "Current liabilities",
            ),
            "debt_to_equity": _safe_multiple(total_debt, total_equity, "Total debt", "Total equity"),
            "interest_coverage": _safe_multiple(ebit, interest_expense, "EBIT", "Interest expense"),
        },
        "disclosure": (
            "All KPIs and ratios are computed deterministically from supplied finite Decimal inputs. "
            "Missing or non-positive denominators return null rather than zero or inferred values."
        ),
    }


def simulate_runway(
    *,
    current_cash: Decimal,
    monthly_revenue: Decimal,
    monthly_opex: Decimal,
    overdue_ar: Decimal = _ZERO,
    delta_monthly_opex: Decimal = _ZERO,
    ar_collection_pct: Decimal = _ZERO,
    mom_revenue_growth_pct: Decimal = _ZERO,
    horizon_months: int = 12,
    as_of_date: date | None = None,
    currency: str = "INR",
    snapshot_id: str | None = None,
) -> dict[str, Any]:
    """Stateless deterministic What-If cash runway simulator (unrounded intermediates, 2-dp presentation)."""
    max_amount = Decimal("1e14")
    for label, val in (
        ("current_cash", current_cash),
        ("monthly_revenue", monthly_revenue),
        ("monthly_opex", monthly_opex),
        ("overdue_ar", overdue_ar),
        ("delta_monthly_opex", abs(delta_monthly_opex)),
    ):
        if not val.is_finite() or val > max_amount:
            raise ValueError(f"{label} must be a finite amount <= {max_amount}.")
    if current_cash < _ZERO:
        raise ValueError("current_cash cannot be negative.")
    if monthly_revenue < _ZERO:
        raise ValueError("monthly_revenue cannot be negative.")
    if monthly_opex < _ZERO:
        raise ValueError("monthly_opex cannot be negative.")
    if overdue_ar < _ZERO:
        raise ValueError("overdue_ar cannot be negative.")
    if ar_collection_pct < _ZERO or ar_collection_pct > _ONE_HUNDRED:
        raise ValueError("ar_collection_pct must be between 0 and 100.")
    if mom_revenue_growth_pct < Decimal("-90") or mom_revenue_growth_pct > Decimal("200"):
        raise ValueError("mom_revenue_growth_pct must be between -90 and 200.")
    if horizon_months < 1 or horizon_months > 24:
        raise ValueError("horizon_months must be between 1 and 24.")

    base_date = as_of_date or datetime.now(UTC).date()
    cash_inflow_boost = overdue_ar * (ar_collection_pct / _ONE_HUNDRED)
    starting_cash_adjusted = current_cash + cash_inflow_boost
    adjusted_opex = max(_ZERO, monthly_opex + delta_monthly_opex)

    baseline_net_burn = monthly_opex - monthly_revenue
    adjusted_net_burn_m1 = adjusted_opex - monthly_revenue

    if baseline_net_burn > _ZERO:
        baseline_runway_months: str | None = dec2(current_cash / baseline_net_burn)
        baseline_runway_reason = None
    else:
        baseline_runway_months = None
        baseline_runway_reason = "Cash-flow positive or break-even at baseline monthly burn."

    growth_factor = Decimal("1") + (mom_revenue_growth_pct / _ONE_HUNDRED)
    running_cash = starting_cash_adjusted
    rev_m = monthly_revenue
    zero_cash_months: Decimal | None = None
    schedule: list[dict[str, Any]] = []

    max_sim_months = max(60, horizon_months)
    for m in range(1, max_sim_months + 1):
        if m > 1:
            rev_m = rev_m * growth_factor
        net_cf = rev_m - adjusted_opex
        prev_cash = running_cash
        running_cash = prev_cash + net_cf

        if zero_cash_months is None and running_cash <= _ZERO:
            if prev_cash <= _ZERO:
                zero_cash_months = _ZERO
            elif net_cf < _ZERO:
                zero_cash_months = Decimal(m - 1) + (prev_cash / (-net_cf))
            else:
                zero_cash_months = Decimal(m)

        if m <= horizon_months:
            schedule.append(
                {
                    "month_index": m,
                    "revenue": dec2(rev_m),
                    "opex": dec2(adjusted_opex),
                    "net_cash_flow": dec2(net_cf),
                    "closing_cash": dec2(running_cash),
                }
            )

    if zero_cash_months is not None:
        simulated_runway_months: str | None = dec2(zero_cash_months)
        zero_cash_days = int((zero_cash_months * Decimal("30.4375")).to_integral_value())
        zero_cash_date: str | None = (base_date + timedelta(days=zero_cash_days)).isoformat()
        runway_status = "finite"
        runway_reason = None
    else:
        simulated_runway_months = None
        zero_cash_date = None
        runway_status = "self_sustaining"
        runway_reason = f"Cash remains positive across the {max_sim_months}-month simulation window."

    return {
        "engine_version": PLANNING_PERFORMANCE_ENGINE_VERSION,
        "currency": currency,
        "stateless": True,
        "snapshot_id": snapshot_id,
        "as_of_date": base_date.isoformat(),
        "baseline": {
            "current_cash": dec2(current_cash),
            "monthly_revenue": dec2(monthly_revenue),
            "monthly_opex": dec2(monthly_opex),
            "overdue_ar": dec2(overdue_ar),
            "monthly_net_burn": dec2(baseline_net_burn),
            "runway_months": baseline_runway_months,
            "runway_reason": baseline_runway_reason,
        },
        "simulated": {
            "cash_inflow_boost": dec2(cash_inflow_boost),
            "starting_cash_adjusted": dec2(starting_cash_adjusted),
            "adjusted_monthly_opex": dec2(adjusted_opex),
            "month1_net_burn": dec2(adjusted_net_burn_m1),
            "runway_months": simulated_runway_months,
            "zero_cash_date": zero_cash_date,
            "runway_status": runway_status,
            "runway_reason": runway_reason,
            "horizon_months": horizon_months,
            "schedule": schedule,
        },
        "disclosure": (
            "Stateless deterministic simulation only; no snapshot records were modified or persisted."
        ),
    }
