"""Pure deterministic CFO Intelligence calculation engine (ID-01..ID-08, DI-R01..DI-R07)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from app.modules.mitra_cfo.engine import (
    BUSINESS_BRIEF_VERSION,
    INTELLIGENCE_ENGINE_VERSION,
    RISK_POLICY_VERSION,
)
from app.modules.mitra_cfo.engine.formatting import dec2, pct2

_ZERO = Decimal("0.00")
_ONE_HUNDRED = Decimal("100")

# Approved ID-04 risk thresholds (management heuristics, evaluated on UNROUNDED ratios — DI-R04).
_OVERDUE_MEDIUM = Decimal("0.25")
_OVERDUE_HIGH = Decimal("0.40")
_CONCENTRATION_MEDIUM = Decimal("0.30")
_CONCENTRATION_HIGH = Decimal("0.50")
_UNKNOWN_DUE_MEDIUM = Decimal("0.10")
_STALE_MEDIUM_DAYS = 7
_STALE_HIGH_DAYS = 30

_HORIZONS = (7, 14, 30)
_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}


@dataclass(frozen=True)
class UploadSnapshotInput:
    workspace_id: str
    upload_id: str
    version_number: int
    content_sha256: str
    contract_version: str
    parser_version: str
    company_id: str
    company_name: str
    as_of_date: date
    financial_year_start: date | None
    currency: str
    cash_and_bank: Decimal
    income_fytd: Decimal | None
    expense_fytd: Decimal | None
    gst_payable: Decimal | None
    gst_registration_type: str | None
    ar_reconciliation_status: str
    ap_reconciliation_status: str


@dataclass(frozen=True)
class SnapshotItemInput:
    side: str  # 'receivables' | 'payables'
    party: str
    bill_no: str
    bill_date: date
    due_date: date | None
    due_date_status: str  # 'known' | 'unknown'
    pending_amount: Decimal
    source_sheet: str
    source_row: int


def _safe_ratio(num: Decimal, den: Decimal) -> Decimal | None:
    if den <= 0:
        return None
    return num / den


def _item_sort_key(item: SnapshotItemInput) -> tuple:
    # Deterministic tie-breaking: highest amount, oldest due_date, party, bill_no, source_row.
    return (-item.pending_amount, item.due_date or date.max, item.party.casefold(), item.bill_no.casefold(), item.source_row)


def _compute_side(items: list[SnapshotItemInput], as_of: date) -> tuple[dict[str, Any], dict[str, Decimal]]:
    total = _ZERO
    confirmed_overdue: list[SnapshotItemInput] = []
    due_today: list[SnapshotItemInput] = []
    not_yet_due: list[SnapshotItemInput] = []
    due_unknown: list[SnapshotItemInput] = []

    buckets = {"1_30": _ZERO, "31_60": _ZERO, "61_90": _ZERO, "91_plus": _ZERO}
    bucket_counts = {"1_30": 0, "31_60": 0, "61_90": 0, "91_plus": 0}
    # DI-R01: Upcoming horizons are STRICTLY FUTURE (0 < days_until_due <= horizon), excluding due_today!
    upcoming = {h: _ZERO for h in _HORIZONS}
    upcoming_counts = {h: 0 for h in _HORIZONS}

    party_totals: dict[str, Decimal] = {}
    party_display: dict[str, str] = {}

    for it in items:
        amt = it.pending_amount
        total += amt
        pkey = it.party.casefold().strip()
        party_totals[pkey] = party_totals.get(pkey, _ZERO) + amt
        # Deterministic canonical display name (lexicographically first observed casing).
        if pkey not in party_display or it.party < party_display[pkey]:
            party_display[pkey] = it.party

        if it.due_date_status == "unknown" or it.due_date is None:
            due_unknown.append(it)
            continue

        days_until_due = (it.due_date - as_of).days
        if days_until_due < 0:
            confirmed_overdue.append(it)
            days_overdue = -days_until_due
            if days_overdue <= 30:
                b = "1_30"
            elif days_overdue <= 60:
                b = "31_60"
            elif days_overdue <= 90:
                b = "61_90"
            else:
                b = "91_plus"
            buckets[b] += amt
            bucket_counts[b] += 1
        elif days_until_due == 0:
            due_today.append(it)
        else:
            not_yet_due.append(it)
            for h in _HORIZONS:
                if 0 < days_until_due <= h:
                    upcoming[h] += amt
                    upcoming_counts[h] += 1

    overdue_total = sum((x.pending_amount for x in confirmed_overdue), _ZERO)
    due_today_total = sum((x.pending_amount for x in due_today), _ZERO)
    not_yet_due_total = sum((x.pending_amount for x in not_yet_due), _ZERO)
    unknown_total = sum((x.pending_amount for x in due_unknown), _ZERO)

    # Concentration (case-normalized party names, deterministic tie-breaking).
    ranked_parties = sorted(
        party_totals.items(),
        key=lambda kv: (-kv[1], party_display[kv[0]].casefold(), party_display[kv[0]]),
    )
    top_1_amt = ranked_parties[0][1] if ranked_parties else _ZERO
    top_3_amt = sum((amt for _, amt in ranked_parties[:3]), _ZERO)
    top_5_amt = sum((amt for _, amt in ranked_parties[:5]), _ZERO)

    top_parties = [
        {
            "party": party_display[pk],
            "amount": dec2(amt),
            "share_pct": pct2(_safe_ratio(amt, total)),
        }
        for pk, amt in ranked_parties[:5]
    ]
    top_overdue = [
        {
            "party": it.party,
            "bill_no": it.bill_no,
            "due_date": it.due_date.isoformat() if it.due_date else None,
            "days_overdue": (as_of - it.due_date).days if it.due_date else 0,
            "amount": dec2(it.pending_amount),
            "source_sheet": it.source_sheet,
            "source_row": it.source_row,
        }
        for it in sorted(confirmed_overdue, key=_item_sort_key)[:5]
    ]

    overdue_ratio = _safe_ratio(overdue_total, total)
    unknown_ratio = _safe_ratio(unknown_total, total)
    top_1_ratio = _safe_ratio(top_1_amt, total)

    payload = {
        "total_outstanding": dec2(total),
        "item_count": len(items),
        "confirmed_overdue": {
            "count": len(confirmed_overdue),
            "total": dec2(overdue_total),
            "share_pct": pct2(overdue_ratio),
        },
        "due_today": {
            "count": len(due_today),
            "total": dec2(due_today_total),
        },
        "not_yet_due": {
            "count": len(not_yet_due),
            "total": dec2(not_yet_due_total),
        },
        "due_date_unknown": {
            "count": len(due_unknown),
            "total": dec2(unknown_total),
            "share_pct": pct2(unknown_ratio),
        },
        "aging_buckets": {
            k: {"label": lbl, "count": bucket_counts[k], "total": dec2(buckets[k])}
            for k, lbl in [
                ("1_30", "1-30 days"),
                ("31_60", "31-60 days"),
                ("61_90", "61-90 days"),
                ("91_plus", "91+ days"),
            ]
        },
        "upcoming_horizons": {
            f"{h}d": {
                "horizon_days": h,
                "count": upcoming_counts[h],
                "total": dec2(upcoming[h]),
                "definition": f"strictly future (0 < days_until_due <= {h}); excludes due_today",
            }
            for h in _HORIZONS
        },
        "concentration": {
            "basis": "case_normalized_party_name",
            "disclosure": "Concentration uses normalized party names and may be affected by inconsistent naming or duplicate entities.",
            "party_count": len(ranked_parties),
            "top_1_share_pct": pct2(top_1_ratio),
            "top_3_share_pct": pct2(_safe_ratio(top_3_amt, total)),
            "top_5_share_pct": pct2(_safe_ratio(top_5_amt, total)),
            "top_parties": top_parties,
        },
        "top_overdue": top_overdue,
    }
    raw_metrics = {
        "total": total,
        "overdue_total": overdue_total,
        "due_today_total": due_today_total,
        "unknown_total": unknown_total,
        "upcoming_7d": upcoming[7],
        "upcoming_14d": upcoming[14],
        "upcoming_30d": upcoming[30],
        "overdue_ratio": overdue_ratio if overdue_ratio is not None else Decimal("-1"),
        "unknown_ratio": unknown_ratio if unknown_ratio is not None else Decimal("-1"),
        "top_1_ratio": top_1_ratio if top_1_ratio is not None else Decimal("-1"),
        "top_1_party": Decimal(len(ranked_parties)),
        "unknown_count": Decimal(len(due_unknown)),
    }
    return payload, raw_metrics


def compute_cfo_intelligence(
    upload: UploadSnapshotInput,
    items: list[SnapshotItemInput],
    *,
    evaluation_date: date | None = None,
    utc_today_override: date | None = None,
) -> dict[str, Any]:
    """Compute full deterministic CFO intelligence JSON with zero side effects."""
    utc_today = utc_today_override if utc_today_override is not None else datetime.now(UTC).date()
    is_override = evaluation_date is not None
    if is_override and evaluation_date > utc_today:
        raise ValueError("evaluation_date cannot be later than current UTC date.")
    eval_date = evaluation_date if evaluation_date is not None else utc_today
    raw_hist_staleness = (eval_date - upload.as_of_date).days
    is_future_dated = raw_hist_staleness < 0
    staleness_days = max(0, raw_hist_staleness)
    raw_curr_staleness = (utc_today - upload.as_of_date).days
    is_currently_future_dated = raw_curr_staleness < 0
    current_staleness_days = max(0, raw_curr_staleness)

    ar_items = [x for x in items if x.side == "receivables"]
    ap_items = [x for x in items if x.side == "payables"]

    ar, ar_raw = _compute_side(ar_items, upload.as_of_date)
    ap, ap_raw = _compute_side(ap_items, upload.as_of_date)

    # DI-R01: Identified obligations = confirmed_overdue + due_today + strictly future upcoming_horizon.
    liquidity: dict[str, Any] = {
        "reported_cash_and_bank": dec2(upload.cash_and_bank),
        "disclaimer": (
            "Reported cash, scheduled receivables, and identified payment obligations do not constitute "
            "a comprehensive cash flow forecast. Unknown due dates and unreported liabilities may materially "
            "change actual liquidity. Scheduled receivables are not guaranteed cash inflows."
        ),
        "horizons": {},
    }
    gap_7d = _ZERO
    for h in _HORIZONS:
        ob = ap_raw["overdue_total"] + ap_raw["due_today_total"] + ap_raw[f"upcoming_{h}d"]
        sched_in = ar_raw[f"upcoming_{h}d"]
        cov = _safe_ratio(upload.cash_and_bank, ob)
        gap = max(_ZERO, ob - upload.cash_and_bank)
        if h == 7:
            gap_7d = gap
        liquidity["horizons"][f"{h}d"] = {
            "horizon_days": h,
            "identified_obligations": dec2(ob),
            "components": {
                "overdue_payables": dec2(ap_raw["overdue_total"]),
                "payables_due_today": dec2(ap_raw["due_today_total"]),
                "future_payables_in_horizon": dec2(ap_raw[f"upcoming_{h}d"]),
            },
            "scheduled_receivables_in_horizon": dec2(sched_in),
            "cash_coverage_ratio": f"{cov.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP):.4f}" if cov is not None else None,
            "cash_coverage_pct": pct2(cov),
            "indicative_funding_gap": dec2(gap),
        }

    net_trade_exposure = ar_raw["total"] - ap_raw["total"]

    # Conditional FYTD performance (never coerce missing to 0; never label audited net profit).
    if upload.income_fytd is not None and upload.expense_fytd is not None:
        surplus = upload.income_fytd - upload.expense_fytd
        margin_ratio = _safe_ratio(surplus, upload.income_fytd)
        fytd = {
            "available": True,
            "income_fytd": dec2(upload.income_fytd),
            "expense_fytd": dec2(upload.expense_fytd),
            "indicative_surplus_deficit": dec2(surplus),
            "indicative_margin_pct": pct2(margin_ratio),
            "label": "Indicative FYTD income less expenses (not audited net profit).",
        }
    else:
        fytd = {
            "available": False,
            "income_fytd": dec2(upload.income_fytd) if upload.income_fytd is not None else None,
            "expense_fytd": dec2(upload.expense_fytd) if upload.expense_fytd is not None else None,
            "indicative_surplus_deficit": None,
            "indicative_margin_pct": None,
            "label": "Incomplete FYTD data; indicative surplus/deficit is not reported.",
        }

    # DI-R04: Deterministic risk indicators evaluated on UNROUNDED Decimal ratios.
    risks: list[dict[str, Any]] = []

    def _add_risk(code: str, severity: str, observed: str, threshold: str, explanation: str) -> None:
        risks.append(
            {
                "code": code,
                "severity": severity,
                "observed_value": observed,
                "threshold": threshold,
                "explanation": explanation,
                "policy_note": "Initial SME management heuristic (not a universal accounting standard).",
            }
        )

    for label, raw, side_name in (("AR", ar_raw, "receivables"), ("AP", ap_raw, "payables")):
        ov_r = raw["overdue_ratio"]
        if ov_r >= _OVERDUE_HIGH:
            _add_risk(
                f"HIGH_OVERDUE_{label}",
                "high",
                f"{pct2(ov_r)}%",
                ">=40.00% (unrounded ratio)",
                f"Confirmed overdue {side_name} represent {pct2(ov_r)}% of total {side_name}.",
            )
        elif ov_r >= _OVERDUE_MEDIUM:
            _add_risk(
                f"HIGH_OVERDUE_{label}",
                "medium",
                f"{pct2(ov_r)}%",
                ">=25.00% (unrounded ratio)",
                f"Confirmed overdue {side_name} represent {pct2(ov_r)}% of total {side_name}.",
            )

        c_r = raw["top_1_ratio"]
        entity = "customer" if label == "AR" else "supplier"
        if c_r >= _CONCENTRATION_HIGH:
            _add_risk(
                f"{'CUSTOMER' if label == 'AR' else 'SUPPLIER'}_CONCENTRATION",
                "high",
                f"{pct2(c_r)}%",
                ">=50.00% (unrounded ratio)",
                f"Top-1 {entity} accounts for {pct2(c_r)}% of total {side_name}.",
            )
        elif c_r >= _CONCENTRATION_MEDIUM:
            _add_risk(
                f"{'CUSTOMER' if label == 'AR' else 'SUPPLIER'}_CONCENTRATION",
                "medium",
                f"{pct2(c_r)}%",
                ">=30.00% (unrounded ratio)",
                f"Top-1 {entity} accounts for {pct2(c_r)}% of total {side_name}.",
            )

    if gap_7d > _ZERO:
        _add_risk(
            "NEAR_TERM_FUNDING_GAP",
            "high",
            dec2(gap_7d),
            ">0.00",
            "Reported cash is below identified 7-day payable obligations (overdue + due today + next 7 days).",
        )

    for label, raw, side_name in (("AR", ar_raw, "receivables"), ("AP", ap_raw, "payables")):
        if raw["unknown_count"] > 0:
            u_r = raw["unknown_ratio"]
            sev = "medium" if u_r >= _UNKNOWN_DUE_MEDIUM else "low"
            _add_risk(
                f"UNKNOWN_DUE_DATES_{label}",
                sev,
                f"{int(raw['unknown_count'])} item(s) ({pct2(u_r)}%)" if u_r >= 0 else f"{int(raw['unknown_count'])} item(s)",
                ">=10.00% medium; >0 low",
                f"{int(raw['unknown_count'])} {side_name} item(s) have unknown due dates and are excluded from confirmed overdue aging.",
            )

    if upload.ar_reconciliation_status != "reconciled" or upload.ap_reconciliation_status != "reconciled":
        _add_risk(
            "UNRECONCILED_CONTROL_TOTAL",
            "medium",
            f"AR={upload.ar_reconciliation_status}, AP={upload.ap_reconciliation_status}",
            "reconciled required on both sides",
            "At least one side was not independently reconciled because optional control totals were omitted (C-02).",
        )

    if not fytd["available"]:
        _add_risk(
            "INCOMPLETE_FYTD_DATA",
            "info",
            "missing income_fytd or expense_fytd",
            "both FYTD fields required",
            "FYTD income or expense is missing; indicative surplus/deficit is omitted.",
        )

    if is_future_dated:
        _add_risk(
            "FUTURE_DATED_SNAPSHOT",
            "info",
            upload.as_of_date.isoformat(),
            f"evaluation_date={eval_date.isoformat()}",
            "Reporting as_of_date is later than the selected evaluation date.",
        )
    elif staleness_days > _STALE_HIGH_DAYS:
        _add_risk(
            "STALE_REPORTING_DATE",
            "high",
            f"{staleness_days} days",
            ">30 days",
            "Reporting date is more than 30 days behind the evaluation date.",
        )
    elif staleness_days > _STALE_MEDIUM_DAYS:
        _add_risk(
            "STALE_REPORTING_DATE",
            "medium",
            f"{staleness_days} days",
            ">7 days",
            "Reporting date is more than 7 days behind the evaluation date.",
        )

    risks.sort(key=lambda r: (_SEVERITY_RANK.get(r["severity"], 9), r["code"]))

    # Deterministic prioritized management actions (no LLM, zero fabricated figures).
    actions: list[dict[str, str]] = []
    if gap_7d > _ZERO:
        actions.append(
            {
                "priority": "high",
                "code": "CLOSE_7D_FUNDING_GAP",
                "action": "Prioritize immediate overdue receivable collections and sequence 7-day supplier payments against available cash.",
            }
        )
    if ar_raw["overdue_total"] > _ZERO:
        actions.append(
            {
                "priority": "high" if ar_raw["overdue_ratio"] >= _OVERDUE_HIGH else "medium",
                "code": "COLLECT_OVERDUE_AR",
                "action": "Follow up with top overdue customers starting with the 91+ day and largest confirmed overdue invoices.",
            }
        )
    if ap_raw["overdue_total"] > _ZERO:
        actions.append(
            {
                "priority": "high" if ap_raw["overdue_ratio"] >= _OVERDUE_HIGH else "medium",
                "code": "REVIEW_OVERDUE_AP",
                "action": "Review confirmed overdue supplier bills and confirm payment commitments.",
            }
        )
    if ar_raw["unknown_count"] > 0 or ap_raw["unknown_count"] > 0:
        actions.append(
            {
                "priority": "medium",
                "code": "COMPLETE_DUE_DATES",
                "action": "Obtain missing due dates for Due Date Unknown items before relying on aging schedules.",
            }
        )
    if not actions:
        actions.append(
            {
                "priority": "low",
                "code": "MAINTAIN_CADENCE",
                "action": "Maintain regular workbook uploads and monitor upcoming 7/14/30-day obligations.",
            }
        )

    return {
        "lineage": {
            "workspace_id": upload.workspace_id,
            "upload_id": upload.upload_id,
            "upload_version": upload.version_number,
            "content_sha256": upload.content_sha256,
            "contract_version": upload.contract_version,
            "parser_version": upload.parser_version,
            "company_id": upload.company_id,
            "company_name": upload.company_name,
            "as_of_date": upload.as_of_date.isoformat(),
            "financial_year_start": upload.financial_year_start.isoformat() if upload.financial_year_start else None,
            "currency": upload.currency,
            "evaluation_date": eval_date.isoformat(),
            "is_historical_eval_override": is_override,
            "utc_current_date": utc_today.isoformat(),
            "intelligence_engine_version": INTELLIGENCE_ENGINE_VERSION,
            "risk_policy_version": RISK_POLICY_VERSION,
            "business_brief_version": BUSINESS_BRIEF_VERSION,
        },
        "data_quality": {
            "ar_reconciliation_status": upload.ar_reconciliation_status,
            "ap_reconciliation_status": upload.ap_reconciliation_status,
            "reconciliation_note": "Control-total agreement reconciles submitted detail against supplied totals; it does not verify general-ledger accuracy.",
            "staleness_days": staleness_days,
            "historical_staleness_days": staleness_days,
            "current_staleness_days": current_staleness_days,
            "is_future_dated_snapshot": is_future_dated,
            "is_currently_future_dated_snapshot": is_currently_future_dated,
            "is_historical_eval_override": is_override,
            "unsupported_transactions_note": "Credit notes, advances, overpayments, and bank overdrafts are excluded/rejected under MVP ingestion contract v1.0.",
        },
        "cash_and_liquidity": liquidity,
        "receivables": ar,
        "payables": ap,
        "working_capital_exposure": {
            "net_trade_exposure": dec2(net_trade_exposure),
            "note": "Net trade exposure (receivables minus payables) is not comprehensive accounting working capital.",
        },
        "fytd_performance": fytd,
        "statutory_exposure": {
            "gst_payable": dec2(upload.gst_payable) if upload.gst_payable is not None else None,
            "gst_registration_type": upload.gst_registration_type,
            "note": "Reported GST values only; statutory filing deadlines and tax liabilities are not computed.",
        },
        "risks": risks,
        "management_actions": actions,
        "unsupported_metrics_excluded": [
            "DSO",
            "DPO",
            "current_ratio",
            "quick_ratio",
            "inventory_turnover",
            "cash_conversion_cycle",
            "audited_net_profit",
            "comprehensive_cash_flow_forecast",
            "composite_risk_score",
        ],
        "accuracy_disclosure": (
            "No LLM-generated financial figures or narrative hallucinations. Financial correctness remains "
            "subject to deterministic calculation, source data quality, and independent acceptance testing (C-06)."
        ),
    }
