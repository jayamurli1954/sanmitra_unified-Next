"""Pure deterministic CFO-04 (Treasury & Liquidity) and CFO-05 (Working Capital) engine.

Adheres strictly to approved Phase R1A GP-01..GP-15 controls:
- Deterministic Decimal arithmetic; unrounded intermediates, 2-dp presentation.
- Due Date Unknown items are separately counted and valued and EXCLUDED from confirmed
  overdue, 30/60/90-day windows, and the 13-week direct cash-flow ladder.
- Non-overlapping 30/60/90-day buckets reported separately from cumulative windows so
  overlapping horizons are never summed as independent flows (CFO-04 §4.3).
- Projected negative cash represents an unfunded shortfall, never a sanctioned overdraft.
- Scheduled receivables are labeled as not guaranteed inflows.
- DSO / DPO / DIO / CCC return None with explicit reason when compatible denominators are
  missing, zero, or negative (never invented or defaulted to 0).
"""

from __future__ import annotations

from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import Any

from app.modules.mitra_cfo.engine.engine import SnapshotItemInput, UploadSnapshotInput
from app.modules.mitra_cfo.engine.formatting import dec2

TREASURY_WC_ENGINE_VERSION = "1.0.0"

_ZERO = Decimal("0.00")
_WEEKS_COUNT = 13


def _safe_days(numerator: Decimal, denominator: Decimal | None, period_days: int, label: str) -> dict[str, Any]:
    if denominator is None:
        return {
            "days": None,
            "numerator": dec2(numerator),
            "denominator": None,
            "period_days": period_days,
            "available": False,
            "reason": f"{label} comparator not supplied; metric withheld (GP-04).",
        }
    if denominator <= _ZERO:
        return {
            "days": None,
            "numerator": dec2(numerator),
            "denominator": dec2(denominator),
            "period_days": period_days,
            "available": False,
            "reason": f"{label} comparator must be positive; ratio unavailable (CFO-05 §4.1).",
        }
    raw = (numerator / denominator) * Decimal(period_days)
    return {
        "days": dec2(raw),
        "raw_days": str(raw),
        "numerator": dec2(numerator),
        "denominator": dec2(denominator),
        "period_days": period_days,
        "available": True,
        "reason": None,
    }


def _bucket_items(items: list[SnapshotItemInput], ref_date: date) -> dict[str, Any]:
    overdue_total = _ZERO
    overdue_count = 0
    due_today_total = _ZERO
    due_today_count = 0
    unknown_total = _ZERO
    unknown_count = 0

    bands = {
        "1_30": {"total": _ZERO, "count": 0},
        "31_60": {"total": _ZERO, "count": 0},
        "61_90": {"total": _ZERO, "count": 0},
        "91_plus": {"total": _ZERO, "count": 0},
    }
    total = _ZERO

    for it in items:
        amt = it.pending_amount
        total += amt
        if it.due_date_status == "unknown" or it.due_date is None:
            unknown_total += amt
            unknown_count += 1
            continue
        delta = (it.due_date - ref_date).days
        if delta < 0:
            overdue_total += amt
            overdue_count += 1
        elif delta == 0:
            due_today_total += amt
            due_today_count += 1
        elif delta <= 30:
            bands["1_30"]["total"] += amt
            bands["1_30"]["count"] += 1
        elif delta <= 60:
            bands["31_60"]["total"] += amt
            bands["31_60"]["count"] += 1
        elif delta <= 90:
            bands["61_90"]["total"] += amt
            bands["61_90"]["count"] += 1
        else:
            bands["91_plus"]["total"] += amt
            bands["91_plus"]["count"] += 1

    cum_30 = bands["1_30"]["total"]
    cum_60 = cum_30 + bands["31_60"]["total"]
    cum_90 = cum_60 + bands["61_90"]["total"]

    return {
        "total": dec2(total),
        "confirmed_overdue": {"total": dec2(overdue_total), "count": overdue_count},
        "due_today": {"total": dec2(due_today_total), "count": due_today_count},
        "due_date_unknown": {"total": dec2(unknown_total), "count": unknown_count},
        "non_overlapping_future_bands": {
            k: {"total": dec2(v["total"]), "count": v["count"]} for k, v in bands.items()
        },
        "cumulative_future_windows": {
            "30d": dec2(cum_30),
            "60d": dec2(cum_60),
            "90d": dec2(cum_90),
        },
        "_raw_total": total,
        "_raw_overdue": overdue_total,
        "_raw_due_today": due_today_total,
    }


def compute_treasury_and_working_capital(
    upload: UploadSnapshotInput,
    items: list[SnapshotItemInput],
    *,
    evaluation_date: date | None = None,
    minimum_cash_buffer: Decimal = _ZERO,
    period_days: int = 365,
    annual_credit_sales: Decimal | None = None,
    annual_credit_purchases: Decimal | None = None,
    annual_cogs: Decimal | None = None,
    inventory_value: Decimal | None = None,
    utc_today_override: date | None = None,
) -> dict[str, Any]:
    utc_today = utc_today_override or datetime_today_utc()
    eval_date = evaluation_date or upload.as_of_date
    if eval_date > utc_today:
        raise ValueError("evaluation_date cannot be later than current UTC date.")
    if minimum_cash_buffer < _ZERO or not minimum_cash_buffer.is_finite():
        raise ValueError("minimum_cash_buffer must be a non-negative finite decimal.")
    if period_days <= 0 or period_days > 366:
        raise ValueError("period_days must be between 1 and 366.")

    for label, val in (
        ("annual_credit_sales", annual_credit_sales),
        ("annual_credit_purchases", annual_credit_purchases),
        ("annual_cogs", annual_cogs),
        ("inventory_value", inventory_value),
    ):
        if val is not None and not val.is_finite():
            raise ValueError(f"{label} must be finite.")

    ar_items = [x for x in items if x.side == "receivables"]
    ap_items = [x for x in items if x.side == "payables"]

    ar_outlook = _bucket_items(ar_items, eval_date)
    ap_outlook = _bucket_items(ap_items, eval_date)

    # CFO-04 §4.3: Rolling 13-week direct cash-flow ladder.
    # Week 1 includes confirmed overdue + due_today + days 1..7 on the exact reference date.
    # Weeks 2..13 cover consecutive non-overlapping 7-day windows.
    # Unknown due dates are strictly excluded from the ladder and reported separately.
    opening = upload.cash_and_bank
    weeks: list[dict[str, Any]] = []
    min_cash: Decimal | None = None
    min_cash_week: int | None = None
    peak_gap = _ZERO
    earliest_negative_week: int | None = None
    earliest_buffer_breach_week: int | None = None

    for w in range(1, _WEEKS_COUNT + 1):
        start_day = eval_date if w == 1 else eval_date + timedelta(days=(w - 1) * 7 + 1)
        end_day = eval_date + timedelta(days=w * 7)

        inflows = _ZERO
        outflows = _ZERO
        inflow_count = 0
        outflow_count = 0

        for it in ar_items:
            if it.due_date_status == "unknown" or it.due_date is None:
                continue
            if (w == 1 and it.due_date <= end_day) or (w > 1 and start_day <= it.due_date <= end_day):
                inflows += it.pending_amount
                inflow_count += 1

        for it in ap_items:
            if it.due_date_status == "unknown" or it.due_date is None:
                continue
            if (w == 1 and it.due_date <= end_day) or (w > 1 and start_day <= it.due_date <= end_day):
                outflows += it.pending_amount
                outflow_count += 1

        net_flow = inflows - outflows
        closing = opening + net_flow
        buffer_gap = max(_ZERO, minimum_cash_buffer - closing)

        if min_cash is None or closing < min_cash:
            min_cash = closing
            min_cash_week = w
        if buffer_gap > peak_gap:
            peak_gap = buffer_gap
        if closing < _ZERO and earliest_negative_week is None:
            earliest_negative_week = w
        if closing < minimum_cash_buffer and earliest_buffer_breach_week is None:
            earliest_buffer_breach_week = w

        weeks.append(
            {
                "week_number": w,
                "start_date": start_day.isoformat(),
                "end_date": end_day.isoformat(),
                "opening_cash": dec2(opening),
                "scheduled_receivables": dec2(inflows),
                "scheduled_receivables_count": inflow_count,
                "confirmed_payables": dec2(outflows),
                "confirmed_payables_count": outflow_count,
                "net_cash_flow": dec2(net_flow),
                "closing_cash": dec2(closing),
                "buffer_gap": dec2(buffer_gap),
                "is_negative": closing < _ZERO,
                "breaches_buffer": closing < minimum_cash_buffer,
            }
        )
        opening = closing

    # CFO-05 §4.1: Working capital efficiency ratios (DSO / DPO / DIO / CCC).
    ar_total_raw = ar_outlook.pop("_raw_total")
    ap_total_raw = ap_outlook.pop("_raw_total")
    ar_outlook.pop("_raw_overdue")
    ar_outlook.pop("_raw_due_today")
    ap_outlook.pop("_raw_overdue")
    ap_outlook.pop("_raw_due_today")

    dso = _safe_days(ar_total_raw, annual_credit_sales, period_days, "Credit sales")
    dpo = _safe_days(ap_total_raw, annual_credit_purchases, period_days, "Credit purchases")
    dio = (
        _safe_days(inventory_value, annual_cogs, period_days, "COGS")
        if inventory_value is not None
        else {
            "days": None,
            "numerator": None,
            "denominator": dec2(annual_cogs) if annual_cogs is not None else None,
            "period_days": period_days,
            "available": False,
            "reason": "Inventory balance not supplied; metric withheld (GP-04).",
        }
    )

    operating_cycle_days: str | None = None
    ccc_days: str | None = None
    ccc_missing: list[str] = []
    if not dso["available"]:
        ccc_missing.append("DSO")
    if not dio["available"]:
        ccc_missing.append("DIO")
    if not dpo["available"]:
        ccc_missing.append("DPO")

    if dso["available"] and dio["available"]:
        oc_raw = Decimal(dso["raw_days"]) + Decimal(dio["raw_days"])
        operating_cycle_days = dec2(oc_raw)
        if dpo["available"]:
            ccc_raw = oc_raw - Decimal(dpo["raw_days"])
            ccc_days = dec2(ccc_raw)

    # Strip internal unrounded strings from external payload.
    for metric in (dso, dpo, dio):
        metric.pop("raw_days", None)

    net_trade_wc = ar_total_raw + (inventory_value or _ZERO) - ap_total_raw

    return {
        "lineage": {
            "workspace_id": upload.workspace_id,
            "upload_id": upload.upload_id,
            "upload_version": upload.version_number,
            "content_sha256": upload.content_sha256,
            "company_id": upload.company_id,
            "company_name": upload.company_name,
            "as_of_date": upload.as_of_date.isoformat(),
            "evaluation_date": eval_date.isoformat(),
            "currency": upload.currency,
            "engine_version": TREASURY_WC_ENGINE_VERSION,
        },
        "treasury_cfo04": {
            "opening_reported_cash": dec2(upload.cash_and_bank),
            "minimum_cash_buffer": dec2(minimum_cash_buffer),
            "minimum_projected_cash": dec2(min_cash) if min_cash is not None else dec2(_ZERO),
            "minimum_projected_cash_week": min_cash_week,
            "peak_buffer_gap": dec2(peak_gap),
            "earliest_negative_week": earliest_negative_week,
            "earliest_buffer_breach_week": earliest_buffer_breach_week,
            "outlook_30_60_90": {
                "receivables": ar_outlook,
                "payables": ap_outlook,
            },
            "rolling_13_week_ladder": weeks,
            "disclosure": (
                "Opening cash is the reported snapshot balance (not bank-verified unrestricted funds). "
                "Scheduled receivables are not guaranteed inflows. Projected negative cash indicates "
                "an unfunded shortfall, not a sanctioned overdraft. Due Date Unknown items are excluded "
                "from the 13-week ladder and 30/60/90-day windows and reported separately."
            ),
        },
        "working_capital_cfo05": {
            "period_days": period_days,
            "receivables_total": dec2(ar_total_raw),
            "payables_total": dec2(ap_total_raw),
            "inventory_value": dec2(inventory_value) if inventory_value is not None else None,
            "net_trade_working_capital": dec2(net_trade_wc),
            "inventory_included_in_ntwc": inventory_value is not None,
            "dso": dso,
            "dpo": dpo,
            "dio": dio,
            "operating_cycle_days": operating_cycle_days,
            "cash_conversion_cycle_days": ccc_days,
            "ccc_missing_components": ccc_missing,
            "disclosure": (
                "DSO/DPO/DIO/CCC are computed deterministically only from supplied positive comparators. "
                "Missing inventory is not assumed to be zero; when omitted, Net Trade Working Capital "
                "equals AR minus AP only."
            ),
        },
    }


def datetime_today_utc() -> date:
    from datetime import datetime

    return datetime.now(UTC).date()
