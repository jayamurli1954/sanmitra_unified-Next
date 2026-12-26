"""Pure deterministic CFO-09 (CapEx & Investment Appraisal) & CFO-10 (Corporate Finance) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- High-precision Decimal arithmetic (no binary floats anywhere in financial math).
- Accounting depreciation is noncash; only incremental cash flows are discounted.
- IRR is computed via bisection ONLY when there is exactly one sign change (no ambiguous multiple-IRR).
- WACC never assumes a universal tax rate; all inputs must be explicitly supplied.
- Analytical advisory (A1-A3) only; capital commitments and borrowing require human A4 approval.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

CAPEX_CORPFINA_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0")
_ONE = Decimal("1")
_ONE_HUNDRED = Decimal("100")


def _npv_at_rate(initial_outlay: Decimal, flows: list[Decimal], rate: Decimal) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 28
        total = -initial_outlay
        base = _ONE + rate
        for t, cf in enumerate(flows, start=1):
            total += cf / (base ** t)
        return total


def _count_sign_changes(series: list[Decimal]) -> int:
    signs = [1 if x > _ZERO else -1 for x in series if x != _ZERO]
    return sum(1 for i in range(1, len(signs)) if signs[i] != signs[i - 1])


def _solve_irr_pct(initial_outlay: Decimal, flows: list[Decimal]) -> tuple[str | None, str | None]:
    full = [-initial_outlay, *flows]
    changes = _count_sign_changes(full)
    if changes == 0:
        return None, "No sign change in cash flows; IRR is undefined."
    if changes > 1:
        return None, "Multiple sign changes detected; single IRR may be ambiguous (CFO-09)."

    low = Decimal("-0.99")
    high = Decimal("5.00")
    f_low = _npv_at_rate(initial_outlay, flows, low)
    f_high = _npv_at_rate(initial_outlay, flows, high)
    if f_low * f_high > _ZERO:
        return None, "IRR lies outside the bounded search range (-99% to +500%)."

    with localcontext() as ctx:
        ctx.prec = 28
        for _ in range(100):
            mid = (low + high) / Decimal("2")
            f_mid = _npv_at_rate(initial_outlay, flows, mid)
            if abs(f_mid) < Decimal("0.0000001") or abs(high - low) < Decimal("0.0000001"):
                return dec2(mid * _ONE_HUNDRED), None
            if f_low * f_mid <= _ZERO:
                high = mid
                f_high = f_mid
            else:
                low = mid
                f_low = f_mid
        mid = (low + high) / Decimal("2")
        return dec2(mid * _ONE_HUNDRED), None


def _payback_period(initial_outlay: Decimal, series: list[Decimal]) -> Decimal | None:
    if initial_outlay == _ZERO:
        return _ZERO
    cum = -initial_outlay
    for t, val in enumerate(series, start=1):
        prev = cum
        cum += val
        if cum >= _ZERO:
            if val <= _ZERO:
                return Decimal(t)
            fraction = (-prev) / val
            return Decimal(t - 1) + fraction
    return None


def compute_capex_appraisal(
    *,
    initial_outlay: Decimal,
    discount_rate_pct: Decimal,
    cash_flows: list[Decimal],
    terminal_net_cash: Decimal = _ZERO,
    currency: str = "INR",
) -> dict[str, Any]:
    if not initial_outlay.is_finite() or initial_outlay < _ZERO:
        raise ValueError("initial_outlay must be a non-negative finite decimal.")
    if not discount_rate_pct.is_finite() or discount_rate_pct < _ZERO:
        raise ValueError("discount_rate_pct must be a non-negative finite decimal.")
    if not cash_flows:
        raise ValueError("At least one future period cash flow is required.")
    if not terminal_net_cash.is_finite():
        raise ValueError("terminal_net_cash must be finite.")
    for idx, cf in enumerate(cash_flows, start=1):
        if not cf.is_finite():
            raise ValueError(f"cash_flows[{idx}] must be finite.")

    effective_flows = list(cash_flows)
    effective_flows[-1] = effective_flows[-1] + terminal_net_cash

    with localcontext() as ctx:
        ctx.prec = 28
        rate = discount_rate_pct / _ONE_HUNDRED
        base = _ONE + rate
        discounted_flows: list[Decimal] = []
        schedule: list[dict[str, Any]] = []
        cum_u = -initial_outlay
        cum_d = -initial_outlay
        pv_inflows = _ZERO

        for t, cf in enumerate(effective_flows, start=1):
            dcf = cf / (base ** t)
            discounted_flows.append(dcf)
            pv_inflows += dcf
            cum_u += cf
            cum_d += dcf
            schedule.append(
                {
                    "period": t,
                    "cash_flow": dec2(cf),
                    "discounted_cash_flow": dec2(dcf),
                    "cumulative_undiscounted": dec2(cum_u),
                    "cumulative_discounted": dec2(cum_d),
                }
            )

        npv = pv_inflows - initial_outlay
        pi = (pv_inflows / initial_outlay) if initial_outlay > _ZERO else None
        payback = _payback_period(initial_outlay, effective_flows)
        disc_payback = _payback_period(initial_outlay, discounted_flows)
        irr_pct, irr_reason = _solve_irr_pct(initial_outlay, effective_flows)

    return {
        "engine_version": CAPEX_CORPFINA_ENGINE_VERSION,
        "currency": currency,
        "inputs": {
            "initial_outlay": dec2(initial_outlay),
            "discount_rate_pct": dec2(discount_rate_pct),
            "terminal_net_cash": dec2(terminal_net_cash),
            "periods": len(effective_flows),
        },
        "metrics": {
            "npv": dec2(npv),
            "pv_of_future_flows": dec2(pv_inflows),
            "profitability_index": dec2(pi) if pi is not None else None,
            "simple_payback_periods": dec2(payback) if payback is not None else None,
            "discounted_payback_periods": dec2(disc_payback) if disc_payback is not None else None,
            "irr_pct": irr_pct,
            "irr_reason": irr_reason,
            "is_npv_positive": npv > _ZERO,
        },
        "schedule": schedule,
        "disclosure": (
            "Accounting depreciation is noncash and excluded unless supplied as verified incremental cash tax "
            "effect. Terminal net cash is added to the final period only. Capital commitments require human A4 approval."
        ),
    }


def compute_corporate_finance_summary(
    *,
    cash_available_for_debt_service: Decimal | None = None,
    principal_due: Decimal | None = None,
    interest_due: Decimal | None = None,
    equity_value: Decimal | None = None,
    debt_value: Decimal | None = None,
    cost_of_equity_pct: Decimal | None = None,
    pre_tax_cost_of_debt_pct: Decimal | None = None,
    effective_tax_rate_pct: Decimal | None = None,
    committed_facility_limit: Decimal | None = None,
    drawn_amount: Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("cash_available_for_debt_service", cash_available_for_debt_service),
        ("principal_due", principal_due),
        ("interest_due", interest_due),
        ("equity_value", equity_value),
        ("debt_value", debt_value),
        ("cost_of_equity_pct", cost_of_equity_pct),
        ("pre_tax_cost_of_debt_pct", pre_tax_cost_of_debt_pct),
        ("effective_tax_rate_pct", effective_tax_rate_pct),
        ("committed_facility_limit", committed_facility_limit),
        ("drawn_amount", drawn_amount),
    ):
        if val is not None and not val.is_finite():
            raise ValueError(f"{label} must be finite.")
    if effective_tax_rate_pct is not None and not (_ZERO <= effective_tax_rate_pct <= _ONE_HUNDRED):
        raise ValueError("effective_tax_rate_pct must be between 0 and 100.")

    # DSCR
    total_debt_service: Decimal | None = None
    dscr: str | None = None
    dscr_reason: str | None = None
    if principal_due is not None and interest_due is not None:
        total_debt_service = principal_due + interest_due
        if cash_available_for_debt_service is None:
            dscr_reason = "CADS not supplied."
        elif total_debt_service <= _ZERO:
            dscr_reason = "Total debt service must be positive."
        else:
            dscr = dec2(cash_available_for_debt_service / total_debt_service)
    else:
        dscr_reason = "Both principal_due and interest_due are required."

    # WACC (never assumes a universal tax rate)
    wacc_pct: str | None = None
    wacc_missing: list[str] = []
    for name, val in (
        ("equity_value", equity_value),
        ("debt_value", debt_value),
        ("cost_of_equity_pct", cost_of_equity_pct),
        ("pre_tax_cost_of_debt_pct", pre_tax_cost_of_debt_pct),
        ("effective_tax_rate_pct", effective_tax_rate_pct),
    ):
        if val is None:
            wacc_missing.append(name)

    wacc_reason: str | None = None
    if wacc_missing:
        wacc_reason = f"Missing required inputs: {', '.join(wacc_missing)}."
    else:
        assert equity_value is not None and debt_value is not None
        assert cost_of_equity_pct is not None and pre_tax_cost_of_debt_pct is not None
        assert effective_tax_rate_pct is not None
        total_cap = equity_value + debt_value
        if total_cap <= _ZERO:
            wacc_reason = "Total capital (equity + debt) must be positive."
        else:
            with localcontext() as ctx:
                ctx.prec = 28
                we = equity_value / total_cap
                wd = debt_value / total_cap
                after_tax_kd = pre_tax_cost_of_debt_pct * (_ONE - (effective_tax_rate_pct / _ONE_HUNDRED))
                wacc_pct = dec2((we * cost_of_equity_pct) + (wd * after_tax_kd))

    # Facility headroom
    headroom: str | None = None
    overdrawn_by: str | None = None
    if committed_facility_limit is not None and drawn_amount is not None:
        diff = committed_facility_limit - drawn_amount
        if diff >= _ZERO:
            headroom = dec2(diff)
            overdrawn_by = dec2(_ZERO)
        else:
            headroom = dec2(_ZERO)
            overdrawn_by = dec2(-diff)

    return {
        "engine_version": CAPEX_CORPFINA_ENGINE_VERSION,
        "currency": currency,
        "debt_service": {
            "cash_available_for_debt_service": dec2(cash_available_for_debt_service) if cash_available_for_debt_service is not None else None,
            "principal_due": dec2(principal_due) if principal_due is not None else None,
            "interest_due": dec2(interest_due) if interest_due is not None else None,
            "total_debt_service": dec2(total_debt_service) if total_debt_service is not None else None,
            "dscr": dscr,
            "reason": dscr_reason,
        },
        "wacc": {
            "wacc_pct": wacc_pct,
            "missing_inputs": wacc_missing,
            "reason": wacc_reason,
        },
        "facility_headroom": {
            "committed_facility_limit": dec2(committed_facility_limit) if committed_facility_limit is not None else None,
            "drawn_amount": dec2(drawn_amount) if drawn_amount is not None else None,
            "undrawn_headroom": headroom,
            "overdrawn_by": overdrawn_by,
        },
        "disclosure": (
            "No universal tax rate, covenant threshold, or financing approval is inferred. "
            "Undrawn facility headroom is not existing settled cash. Financing commitments require human A4 approval."
        ),
    }
