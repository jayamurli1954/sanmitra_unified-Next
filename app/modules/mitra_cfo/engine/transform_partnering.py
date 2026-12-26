"""Pure deterministic CFO-14 (Finance Process Transformation) & CFO-15 (Business Partnering) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Capacity/hours released are strictly distinguished from realised payroll cash savings (CR-18-07).
- Zero or missing denominators return None with explicit reason (never invented).
- Functional scorecards apply direction-aware variance (higher_is_better vs lower_is_better).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

TRANSFORM_PARTNER_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0")
_ONE_HUNDRED = Decimal("100")


def compute_transformation_roi(
    *,
    baseline_close_days: Decimal | None = None,
    target_close_days: Decimal | None = None,
    manual_hours_per_month: Decimal | None = None,
    automation_hours_saved_per_month: Decimal | None = None,
    hourly_rate: Decimal | None = None,
    implementation_cost: Decimal | None = None,
    recurring_monthly_cost: Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("baseline_close_days", baseline_close_days),
        ("target_close_days", target_close_days),
        ("manual_hours_per_month", manual_hours_per_month),
        ("automation_hours_saved_per_month", automation_hours_saved_per_month),
        ("hourly_rate", hourly_rate),
        ("implementation_cost", implementation_cost),
        ("recurring_monthly_cost", recurring_monthly_cost),
    ):
        if val is not None and (not val.is_finite() or val < _ZERO):
            raise ValueError(f"{label} must be a non-negative finite decimal.")

    if (
        manual_hours_per_month is not None
        and automation_hours_saved_per_month is not None
        and automation_hours_saved_per_month > manual_hours_per_month
    ):
        raise ValueError("automation_hours_saved_per_month cannot exceed manual_hours_per_month.")

    with localcontext() as ctx:
        ctx.prec = 28
        close_reduction_days: str | None = None
        close_reduction_pct: str | None = None
        if baseline_close_days is not None and target_close_days is not None:
            red = baseline_close_days - target_close_days
            close_reduction_days = dec2(red)
            if baseline_close_days > _ZERO:
                close_reduction_pct = dec2((red / baseline_close_days) * _ONE_HUNDRED)

        est_capacity_value: Decimal | None = None
        if automation_hours_saved_per_month is not None and hourly_rate is not None:
            est_capacity_value = automation_hours_saved_per_month * hourly_rate

        net_monthly_value: Decimal | None = None
        if est_capacity_value is not None:
            rec = recurring_monthly_cost if recurring_monthly_cost is not None else _ZERO
            net_monthly_value = est_capacity_value - rec

        payback_months: str | None = None
        payback_reason: str | None = None
        if implementation_cost is None:
            payback_reason = "implementation_cost not supplied."
        elif net_monthly_value is None:
            payback_reason = "Hours saved and hourly rate are required to estimate capacity value."
        elif net_monthly_value <= _ZERO:
            payback_reason = "Estimated net monthly benefit must be positive to compute payback."
        else:
            payback_months = dec2(implementation_cost / net_monthly_value)

    return {
        "engine_version": TRANSFORM_PARTNER_ENGINE_VERSION,
        "currency": currency,
        "close_cycle": {
            "baseline_close_days": dec2(baseline_close_days) if baseline_close_days is not None else None,
            "target_close_days": dec2(target_close_days) if target_close_days is not None else None,
            "reduction_days": close_reduction_days,
            "reduction_pct": close_reduction_pct,
        },
        "capacity_and_roi": {
            "hours_saved_per_month": (
                dec2(automation_hours_saved_per_month) if automation_hours_saved_per_month is not None else None
            ),
            "estimated_monthly_capacity_value": dec2(est_capacity_value) if est_capacity_value is not None else None,
            "net_monthly_estimated_value": dec2(net_monthly_value) if net_monthly_value is not None else None,
            "estimated_payback_months": payback_months,
            "payback_reason": payback_reason,
        },
        "disclosure": (
            "Released staff hours represent estimated capacity value only — NOT realised payroll cash savings "
            "unless actual expenditure or outsourced fees decrease (CFO-14 / CFO-18 CR-18-07)."
        ),
    }


@dataclass(frozen=True)
class PartneringMetricInput:
    department: str
    metric_name: str
    direction: str  # 'higher_is_better' | 'lower_is_better'
    target_value: Decimal
    actual_value: Decimal


def compute_partnering_scorecard(metrics: list[PartneringMetricInput]) -> dict[str, Any]:
    if not metrics:
        raise ValueError("At least one partnering metric is required.")

    rows: list[dict[str, Any]] = []
    fav_count = 0
    adv_count = 0
    on_target_count = 0

    for m in metrics:
        if not m.department.strip() or not m.metric_name.strip():
            raise ValueError("Department and metric_name cannot be empty.")
        if m.direction not in ("higher_is_better", "lower_is_better"):
            raise ValueError(f"Invalid direction '{m.direction}'.")
        if not m.target_value.is_finite() or not m.actual_value.is_finite():
            raise ValueError("Target and actual values must be finite decimals.")

        raw_var = m.actual_value - m.target_value
        fav_var = raw_var if m.direction == "higher_is_better" else (m.target_value - m.actual_value)
        if fav_var > _ZERO:
            st = "favourable"
            fav_count += 1
        elif fav_var < _ZERO:
            st = "adverse"
            adv_count += 1
        else:
            st = "on_target"
            on_target_count += 1

        var_pct: str | None = None
        if m.target_value != _ZERO:
            with localcontext() as ctx:
                ctx.prec = 28
                var_pct = dec2((fav_var / abs(m.target_value)) * _ONE_HUNDRED)

        rows.append(
            {
                "department": m.department.strip(),
                "metric_name": m.metric_name.strip(),
                "direction": m.direction,
                "target_value": dec2(m.target_value),
                "actual_value": dec2(m.actual_value),
                "favourable_variance": dec2(fav_var),
                "variance_pct": var_pct,
                "status": st,
            }
        )

    return {
        "engine_version": TRANSFORM_PARTNER_ENGINE_VERSION,
        "metrics": rows,
        "summary": {
            "total": len(rows),
            "favourable": fav_count,
            "adverse": adv_count,
            "on_target": on_target_count,
        },
        "disclosure": (
            "Scorecard facilitates functional collaboration and trade-off discussions (CFO-15). "
            "Targets and operational decisions remain with authorised department owners (A4)."
        ),
    }
