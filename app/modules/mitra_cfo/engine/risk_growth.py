"""Pure deterministic CFO-11 (Concentration HHI & Expected Loss) & CFO-16 (Growth & Enterprise Value) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- HHI computed on both 0-1 and 0-10000 scales with explicit positive total denominator.
- Expected loss = sum(p_i * L_i) strictly ONLY when probabilities are finite in [0, 1] and sum to 1.
- Growing revenue alone never establishes economic value, cash availability, or market price (CFO-16).
- All outputs are analytical advisory (A1-A3); risk acceptance and valuation decisions remain human (A4).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

RISK_GROWTH_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0")
_ONE = Decimal("1")
_ONE_HUNDRED = Decimal("100")
_TEN_THOUSAND = Decimal("10000")
_PROB_SUM_TOL = Decimal("0.0001")


@dataclass(frozen=True)
class ExposureItem:
    counterparty: str
    amount: Decimal


@dataclass(frozen=True)
class LossScenario:
    scenario: str
    probability: Decimal
    loss_amount: Decimal


def compute_concentration_hhi(
    exposures: list[ExposureItem],
    *,
    currency: str = "INR",
) -> dict[str, Any]:
    if not exposures:
        raise ValueError("At least one exposure item is required.")

    totals_by_party: dict[str, Decimal] = {}
    display_by_party: dict[str, str] = {}
    for item in exposures:
        if not item.counterparty.strip():
            raise ValueError("Counterparty name cannot be empty.")
        if not item.amount.is_finite() or item.amount < _ZERO:
            raise ValueError("Exposure amounts must be non-negative finite decimals.")
        key = item.counterparty.casefold().strip()
        totals_by_party[key] = totals_by_party.get(key, _ZERO) + item.amount
        if key not in display_by_party:
            display_by_party[key] = item.counterparty.strip()

    total_eligible = sum(totals_by_party.values(), _ZERO)
    if total_eligible <= _ZERO:
        return {
            "engine_version": RISK_GROWTH_ENGINE_VERSION,
            "currency": currency,
            "total_eligible_exposure": dec2(_ZERO),
            "hhi_unit": None,
            "hhi_10000": None,
            "shares": [],
            "reason": "Total eligible exposure must be positive to compute concentration shares and HHI.",
        }

    with localcontext() as ctx:
        ctx.prec = 28
        hhi_unit = _ZERO
        shares: list[dict[str, Any]] = []
        ordered = sorted(totals_by_party.items(), key=lambda kv: (-kv[1], display_by_party[kv[0]].casefold()))
        for key, amt in ordered:
            share = amt / total_eligible
            hhi_unit += share * share
            shares.append(
                {
                    "counterparty": display_by_party[key],
                    "amount": dec2(amt),
                    "share_pct": dec2(share * _ONE_HUNDRED),
                }
            )
        hhi_10000 = hhi_unit * _TEN_THOUSAND

    return {
        "engine_version": RISK_GROWTH_ENGINE_VERSION,
        "currency": currency,
        "total_eligible_exposure": dec2(total_eligible),
        "hhi_unit": f"{hhi_unit:.4f}",
        "hhi_10000": dec2(hhi_10000),
        "shares": shares,
        "reason": None,
        "disclosure": (
            "HHI assumes supplied exposures belong to distinct non-overlapping counterparty groups. "
            "No universal concentration threshold or risk rating is inferred (CFO-11)."
        ),
    }


def compute_expected_loss(
    scenarios: list[LossScenario],
    *,
    currency: str = "INR",
) -> dict[str, Any]:
    if not scenarios:
        raise ValueError("At least one scenario is required.")

    prob_sum = _ZERO
    for s in scenarios:
        if not s.scenario.strip():
            raise ValueError("Scenario name cannot be empty.")
        if not s.probability.is_finite() or s.probability < _ZERO or s.probability > _ONE:
            raise ValueError("Each scenario probability must be finite and in [0, 1].")
        if not s.loss_amount.is_finite() or s.loss_amount < _ZERO:
            raise ValueError("Each scenario loss_amount must be finite and non-negative.")
        prob_sum += s.probability

    if abs(prob_sum - _ONE) > _PROB_SUM_TOL:
        return {
            "engine_version": RISK_GROWTH_ENGINE_VERSION,
            "currency": currency,
            "expected_loss": None,
            "probability_sum": f"{prob_sum:.4f}",
            "available": False,
            "reason": "Scenario probabilities must sum to 1.00 across mutually exclusive, exhaustive scenarios (CFO-11).",
        }

    with localcontext() as ctx:
        ctx.prec = 28
        el = sum((s.probability * s.loss_amount for s in scenarios), _ZERO)
        max_loss = max(s.loss_amount for s in scenarios)

    return {
        "engine_version": RISK_GROWTH_ENGINE_VERSION,
        "currency": currency,
        "expected_loss": dec2(el),
        "worst_case_loss": dec2(max_loss),
        "probability_sum": f"{prob_sum:.4f}",
        "available": True,
        "reason": None,
        "disclosure": (
            "Expected loss is computed only from evidenced, mutually exclusive probabilities summing to 1.00. "
            "Unknown probabilities prohibit unqualified expected values (CFO-11)."
        ),
    }


def compute_growth_and_value(
    *,
    prior_revenue: Decimal | None = None,
    current_revenue: Decimal | None = None,
    ebitda: Decimal | None = None,
    nopat: Decimal | None = None,
    invested_capital: Decimal | None = None,
    wacc_pct: Decimal | None = None,
    ev_ebitda_multiple: Decimal | None = None,
    net_debt: Decimal | None = None,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("prior_revenue", prior_revenue),
        ("current_revenue", current_revenue),
        ("ebitda", ebitda),
        ("nopat", nopat),
        ("invested_capital", invested_capital),
        ("wacc_pct", wacc_pct),
        ("ev_ebitda_multiple", ev_ebitda_multiple),
        ("net_debt", net_debt),
    ):
        if val is not None and not val.is_finite():
            raise ValueError(f"{label} must be finite.")

    with localcontext() as ctx:
        ctx.prec = 28
        rev_growth_pct: str | None = None
        rev_growth_raw: Decimal | None = None
        if prior_revenue is not None and current_revenue is not None and prior_revenue > _ZERO:
            rev_growth_raw = ((current_revenue - prior_revenue) / prior_revenue) * _ONE_HUNDRED
            rev_growth_pct = dec2(rev_growth_raw)

        ebitda_margin_pct: str | None = None
        ebitda_margin_raw: Decimal | None = None
        if ebitda is not None and current_revenue is not None and current_revenue > _ZERO:
            ebitda_margin_raw = (ebitda / current_revenue) * _ONE_HUNDRED
            ebitda_margin_pct = dec2(ebitda_margin_raw)

        rule_of_40: str | None = None
        if rev_growth_raw is not None and ebitda_margin_raw is not None:
            rule_of_40 = dec2(rev_growth_raw + ebitda_margin_raw)

        roic_pct: str | None = None
        if nopat is not None and invested_capital is not None and invested_capital > _ZERO:
            roic_pct = dec2((nopat / invested_capital) * _ONE_HUNDRED)

        economic_profit: str | None = None
        if nopat is not None and invested_capital is not None and wacc_pct is not None:
            capital_charge = invested_capital * (wacc_pct / _ONE_HUNDRED)
            economic_profit = dec2(nopat - capital_charge)

        indicative_ev: str | None = None
        indicative_equity_value: str | None = None
        if ebitda is not None and ev_ebitda_multiple is not None and ev_ebitda_multiple >= _ZERO:
            ev = ebitda * ev_ebitda_multiple
            indicative_ev = dec2(ev)
            if net_debt is not None:
                indicative_equity_value = dec2(ev - net_debt)

    return {
        "engine_version": RISK_GROWTH_ENGINE_VERSION,
        "currency": currency,
        "growth_metrics": {
            "revenue_growth_pct": rev_growth_pct,
            "ebitda_margin_pct": ebitda_margin_pct,
            "growth_plus_margin_pct": rule_of_40,
            "roic_pct": roic_pct,
            "economic_profit": economic_profit,
        },
        "indicative_valuation": {
            "indicative_enterprise_value": indicative_ev,
            "indicative_equity_value": indicative_equity_value,
        },
        "disclosure": (
            "Growing revenue alone does not establish economic value, cash availability, or a higher market price. "
            "Indicative EV multiples are illustrative scenarios only and require independent valuation review (CFO-16)."
        ),
    }
