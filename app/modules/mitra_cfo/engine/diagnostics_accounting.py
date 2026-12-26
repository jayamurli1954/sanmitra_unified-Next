"""Pure deterministic CFO-01 (Diagnostic Readiness) & CFO-02 (Accounting Oversight) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Read-only oversight only: never posts journals, modifies ledgers, or invents balancing plugs.
- Readiness uses strict 4-tier classification (verified / conditional / incomplete / blocked);
  overall readiness equals the worst dataset state (blockers are never averaged away).
- Exact Decimal arithmetic for Trial Balance debit/credit checks, opening continuity, and
  bank-to-book reconciliation bridges.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.modules.mitra_cfo.engine.formatting import dec2

DIAGNOSTICS_ACCOUNTING_VERSION = "1.0.0"

_ZERO = Decimal("0.00")
_READINESS_RANK = {"verified": 0, "conditional": 1, "incomplete": 2, "blocked": 3}


@dataclass(frozen=True)
class DatasetReadinessInput:
    dataset_name: str
    has_source_evidence: bool
    reconciled: bool
    is_fresh: bool
    has_critical_blocker: bool = False
    notes: str | None = None


def evaluate_diagnostic_readiness(
    *,
    company_name: str,
    diagnostic_depth: str,
    datasets: list[DatasetReadinessInput],
) -> dict[str, Any]:
    if not company_name.strip():
        raise ValueError("company_name cannot be empty.")
    if diagnostic_depth not in ("essential", "comprehensive", "strategic"):
        raise ValueError("diagnostic_depth must be essential, comprehensive, or strategic.")
    if not datasets:
        raise ValueError("At least one dataset readiness item is required.")

    evaluated: list[dict[str, Any]] = []
    counts = {"verified": 0, "conditional": 0, "incomplete": 0, "blocked": 0}
    overall = "verified"

    for ds in datasets:
        if not ds.dataset_name.strip():
            raise ValueError("dataset_name cannot be empty.")
        if ds.has_critical_blocker:
            state = "blocked"
            reason = "Critical blocker present; affected conclusions withheld."
        elif not ds.has_source_evidence:
            state = "incomplete"
            reason = "Required source evidence missing."
        elif not ds.reconciled or not ds.is_fresh:
            state = "conditional"
            parts = []
            if not ds.reconciled:
                parts.append("not reconciled")
            if not ds.is_fresh:
                parts.append("stale evidence")
            reason = f"Qualified ({', '.join(parts)})."
        else:
            state = "verified"
            reason = "Evidenced, reconciled, and current."

        counts[state] += 1
        if _READINESS_RANK[state] > _READINESS_RANK[overall]:
            overall = state

        evaluated.append(
            {
                "dataset_name": ds.dataset_name.strip(),
                "readiness_state": state,
                "reason": reason,
                "notes": ds.notes.strip() if ds.notes else None,
            }
        )

    return {
        "engine_version": DIAGNOSTICS_ACCOUNTING_VERSION,
        "company_name": company_name.strip(),
        "diagnostic_depth": diagnostic_depth,
        "overall_readiness": overall,
        "counts": counts,
        "datasets": evaluated,
        "disclosure": (
            "Overall readiness reflects the weakest required dataset state (blockers are never averaged away). "
            "Diagnostic depth configures scope without waiving mandatory evidence or isolation controls (CFO-01)."
        ),
    }


@dataclass(frozen=True)
class TrialBalanceLineInput:
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    account_type: str | None = None
    prior_closing_net: Decimal | None = None
    current_opening_net: Decimal | None = None


def check_trial_balance_integrity(
    lines: list[TrialBalanceLineInput],
    *,
    currency: str = "INR",
) -> dict[str, Any]:
    if not lines:
        raise ValueError("At least one trial balance line is required.")

    total_debits = _ZERO
    total_credits = _ZERO
    unmapped: list[dict[str, str]] = []
    continuity_mismatches: list[dict[str, Any]] = []

    for ln in lines:
        if not ln.account_code.strip() or not ln.account_name.strip():
            raise ValueError("account_code and account_name are required.")
        if not ln.debit.is_finite() or not ln.credit.is_finite():
            raise ValueError("Debit and credit amounts must be finite decimals.")
        if ln.debit < _ZERO or ln.credit < _ZERO:
            raise ValueError("Debit and credit columns must be non-negative.")
        total_debits += ln.debit
        total_credits += ln.credit

        if not ln.account_type or not ln.account_type.strip():
            unmapped.append({"account_code": ln.account_code.strip(), "account_name": ln.account_name.strip()})

        if ln.prior_closing_net is not None and ln.current_opening_net is not None:
            if not ln.prior_closing_net.is_finite() or not ln.current_opening_net.is_finite():
                raise ValueError("Continuity balances must be finite decimals.")
            diff = ln.current_opening_net - ln.prior_closing_net
            if diff != _ZERO:
                continuity_mismatches.append(
                    {
                        "account_code": ln.account_code.strip(),
                        "account_name": ln.account_name.strip(),
                        "prior_closing_net": dec2(ln.prior_closing_net),
                        "current_opening_net": dec2(ln.current_opening_net),
                        "difference": dec2(diff),
                    }
                )

    imbalance = total_debits - total_credits
    is_balanced = imbalance == _ZERO
    if not is_balanced:
        tb_status = "out_of_balance"
    elif continuity_mismatches:
        tb_status = "continuity_mismatch"
    else:
        tb_status = "balanced"

    return {
        "engine_version": DIAGNOSTICS_ACCOUNTING_VERSION,
        "currency": currency,
        "status": tb_status,
        "is_balanced": is_balanced,
        "line_count": len(lines),
        "total_debits": dec2(total_debits),
        "total_credits": dec2(total_credits),
        "imbalance": dec2(imbalance),
        "unmapped_account_count": len(unmapped),
        "unmapped_accounts": unmapped,
        "opening_continuity_mismatch_count": len(continuity_mismatches),
        "opening_continuity_mismatches": continuity_mismatches,
        "disclosure": (
            "Read-only trial balance verification (CFO-02). Balanced debits and credits do not "
            "establish completeness, statutory compliance, or audit assurance."
        ),
    }


def reconcile_bank_to_book(
    *,
    book_balance: Decimal,
    bank_statement_balance: Decimal,
    deposits_in_transit: Decimal = _ZERO,
    unpresented_cheques: Decimal = _ZERO,
    bank_charges_unrecorded: Decimal = _ZERO,
    direct_credits_unrecorded: Decimal = _ZERO,
    currency: str = "INR",
) -> dict[str, Any]:
    for label, val in (
        ("book_balance", book_balance),
        ("bank_statement_balance", bank_statement_balance),
        ("deposits_in_transit", deposits_in_transit),
        ("unpresented_cheques", unpresented_cheques),
        ("bank_charges_unrecorded", bank_charges_unrecorded),
        ("direct_credits_unrecorded", direct_credits_unrecorded),
    ):
        if not val.is_finite():
            raise ValueError(f"{label} must be finite.")

    adjusted_bank = bank_statement_balance + deposits_in_transit - unpresented_cheques
    adjusted_book = book_balance - bank_charges_unrecorded + direct_credits_unrecorded
    unexplained = adjusted_bank - adjusted_book
    is_reconciled = unexplained == _ZERO

    return {
        "engine_version": DIAGNOSTICS_ACCOUNTING_VERSION,
        "currency": currency,
        "is_reconciled": is_reconciled,
        "status": "reconciled" if is_reconciled else "unreconciled_difference",
        "book_balance": dec2(book_balance),
        "bank_statement_balance": dec2(bank_statement_balance),
        "adjusted_bank_balance": dec2(adjusted_bank),
        "adjusted_book_balance": dec2(adjusted_book),
        "unexplained_difference": dec2(unexplained),
        "disclosure": (
            "Read-only bank-to-book bridge (CFO-02.07). Unexplained differences are never auto-adjusted "
            "or forced to zero. Adjusting entries require authorised human review and posting (A4)."
        ),
    }
