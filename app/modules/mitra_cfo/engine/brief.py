"""Deterministic 12-section CFO Business Brief renderer (ID-05, C-05 UTF-8, DI-F04, DI-R07)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.modules.mitra_cfo.engine.formatting import escape_markdown, escape_plain_text, format_inr


def _fmt_inr_str(val: str | None) -> str:
    if val is None:
        return "Not provided"
    return format_inr(Decimal(val))


def _conc_summary(conc: dict[str, Any], entity_label: str, *, escape_fn) -> str:
    t1 = conc["top_1_share_pct"]
    t3 = conc["top_3_share_pct"]
    t5 = conc["top_5_share_pct"]
    if t1 is None:
        return f"{entity_label} Concentration: N/A (zero outstanding balance)"
    top = conc["top_parties"][0] if conc["top_parties"] else None
    top_str = f"Largest: {escape_fn(top['party'])} ({_fmt_inr_str(top['amount'])}, {top['share_pct']}%)" if top else ""
    return f"{entity_label} Concentration: Top-1 {t1}% | Top-3 {t3}% | Top-5 {t5}%{(' | ' + top_str) if top_str else ''}"


def render_business_brief(intel: dict[str, Any]) -> dict[str, Any]:
    """Produce structured JSON, clean UTF-8 Markdown, and independently rendered UTF-8 plain text."""
    lin = intel["lineage"]
    dq = intel["data_quality"]
    liq = intel["cash_and_liquidity"]
    h7 = liq["horizons"]["7d"]
    ar = intel["receivables"]
    ap = intel["payables"]
    wc = intel["working_capital_exposure"]
    fytd = intel["fytd_performance"]
    stat = intel["statutory_exposure"]
    risks = intel["risks"]
    actions = intel["management_actions"]

    co_md = escape_markdown(lin["company_name"])
    co_txt = escape_plain_text(lin["company_name"])
    cid_md = escape_markdown(lin["company_id"])
    cid_txt = escape_plain_text(lin["company_id"])
    fy_str = lin["financial_year_start"] or "Not provided"
    hist_note = (
        f"Historical evaluation override active (selected {lin['evaluation_date']} vs current UTC {lin['utc_current_date']})."
        if dq["is_historical_eval_override"]
        else f"Evaluated at current UTC date ({lin['utc_current_date']})."
    )
    future_note = (
        " Future-dated snapshot relative to current UTC date."
        if dq.get("is_currently_future_dated_snapshot")
        else ""
    )

    md_lines = [
        f"# CFO Business Brief — {co_md}",
        f"**Company ID:** {cid_md} | **FY Start:** {fy_str} | **Reporting Date:** {lin['as_of_date']} | **Evaluation Date:** {lin['evaluation_date']} | **Currency:** {lin['currency']}",
        "",
        "## 1. Executive Financial Summary",
        f"- Reported Cash & Bank: {_fmt_inr_str(liq['reported_cash_and_bank'])}",
        f"- Total Receivables: {_fmt_inr_str(ar['total_outstanding'])} (Confirmed Overdue: {_fmt_inr_str(ar['confirmed_overdue']['total'])})",
        f"- Total Payables: {_fmt_inr_str(ap['total_outstanding'])} (Confirmed Overdue: {_fmt_inr_str(ap['confirmed_overdue']['total'])})",
        f"- Net Trade Exposure (AR - AP): {_fmt_inr_str(wc['net_trade_exposure'])}",
        "",
        "## 2. Data Quality & Reconciliation",
        f"- Receivables Reconciliation: {dq['ar_reconciliation_status']}",
        f"- Payables Reconciliation: {dq['ap_reconciliation_status']}",
        f"- Historical Staleness (vs evaluation date): {dq['historical_staleness_days']} day(s)",
        f"- Current Staleness (vs UTC {lin['utc_current_date']}): {dq['current_staleness_days']} day(s)",
        f"- Evaluation Mode: {escape_markdown(hist_note + future_note)}",
        f"- {dq['reconciliation_note']}",
        "",
        "## 3. Cash & 7-Day Liquidity",
        f"- Identified 7d Obligations (Overdue + Due Today + Next 7d): {_fmt_inr_str(h7['identified_obligations'])}",
        f"- Scheduled 7d Receivables (not guaranteed inflows): {_fmt_inr_str(h7['scheduled_receivables_in_horizon'])}",
        f"- Cash Coverage (7d): {h7['cash_coverage_pct'] + '%' if h7['cash_coverage_pct'] is not None else 'N/A (zero obligations)'}",
        f"- Indicative 7d Funding Gap: {_fmt_inr_str(h7['indicative_funding_gap'])}",
        "",
        "## 4. Receivables Intelligence",
        f"- Confirmed Overdue: {_fmt_inr_str(ar['confirmed_overdue']['total'])} ({ar['confirmed_overdue']['count']} item(s))",
        f"- Due Today: {_fmt_inr_str(ar['due_today']['total'])} ({ar['due_today']['count']} item(s))",
        f"- Not Yet Due: {_fmt_inr_str(ar['not_yet_due']['total'])} ({ar['not_yet_due']['count']} item(s))",
        f"- Due Date Unknown (excluded from overdue): {_fmt_inr_str(ar['due_date_unknown']['total'])} ({ar['due_date_unknown']['count']} item(s))",
        f"- Confirmed Aging: 1-30d {_fmt_inr_str(ar['aging_buckets']['1_30']['total'])} | 31-60d {_fmt_inr_str(ar['aging_buckets']['31_60']['total'])} | 61-90d {_fmt_inr_str(ar['aging_buckets']['61_90']['total'])} | 91+d {_fmt_inr_str(ar['aging_buckets']['91_plus']['total'])}",
        f"- {_conc_summary(ar['concentration'], 'Customer', escape_fn=escape_markdown)}",
        "",
        "## 5. Payables Intelligence",
        f"- Confirmed Overdue: {_fmt_inr_str(ap['confirmed_overdue']['total'])} ({ap['confirmed_overdue']['count']} item(s))",
        f"- Due Today: {_fmt_inr_str(ap['due_today']['total'])} ({ap['due_today']['count']} item(s))",
        f"- Not Yet Due: {_fmt_inr_str(ap['not_yet_due']['total'])} ({ap['not_yet_due']['count']} item(s))",
        f"- Due Date Unknown (excluded from overdue): {_fmt_inr_str(ap['due_date_unknown']['total'])} ({ap['due_date_unknown']['count']} item(s))",
        f"- Confirmed Aging: 1-30d {_fmt_inr_str(ap['aging_buckets']['1_30']['total'])} | 31-60d {_fmt_inr_str(ap['aging_buckets']['31_60']['total'])} | 61-90d {_fmt_inr_str(ap['aging_buckets']['61_90']['total'])} | 91+d {_fmt_inr_str(ap['aging_buckets']['91_plus']['total'])}",
        f"- {_conc_summary(ap['concentration'], 'Supplier', escape_fn=escape_markdown)}",
        "",
        "## 6. Working Capital Exposure",
        f"- Net Trade Exposure: {_fmt_inr_str(wc['net_trade_exposure'])} ({wc['note']})",
        "",
        "## 7. FYTD Performance",
    ]
    if fytd["available"]:
        md_lines.extend(
            [
                f"- Income FYTD: {_fmt_inr_str(fytd['income_fytd'])}",
                f"- Expense FYTD: {_fmt_inr_str(fytd['expense_fytd'])}",
                f"- Indicative Surplus/Deficit: {_fmt_inr_str(fytd['indicative_surplus_deficit'])} ({fytd['label']})",
            ]
        )
    else:
        md_lines.append(f"- {fytd['label']}")

    md_lines.extend(
        [
            "",
            "## 8. Statutory Exposure",
            f"- Reported GST Payable: {_fmt_inr_str(stat['gst_payable'])}",
            f"- GST Registration Type: {escape_markdown(stat['gst_registration_type']) if stat['gst_registration_type'] else 'Not provided'}",
            "",
            "## 9. Risk Indicators",
        ]
    )
    for r in risks:
        md_lines.append(f"- [{r['severity'].upper()}] {r['code']}: {escape_markdown(r['explanation'])}")

    md_lines.extend(["", "## 10. Prioritized Management Actions"])
    for a in actions:
        md_lines.append(f"- [{a['priority'].upper()}] {a['code']}: {escape_markdown(a['action'])}")

    md_lines.extend(
        [
            "",
            "## 11. Limitations & Excluded Metrics",
            f"- {liq['disclaimer']}",
            f"- {dq['unsupported_transactions_note']}",
            f"- {intel['accuracy_disclosure']}",
            "",
            "## 12. Lineage",
            f"- Workspace ID: `{lin['workspace_id']}` | Upload ID: `{lin['upload_id']}` (v{lin['upload_version']})",
            f"- SHA-256: `{lin['content_sha256']}` | Reporting Date: {lin['as_of_date']} | FY Start: {fy_str} | Eval Date: {lin['evaluation_date']} | UTC Current: {lin['utc_current_date']}",
            f"- Versions: contract `{lin['contract_version']}`, parser `{lin['parser_version']}`, engine `{lin['intelligence_engine_version']}`, risk `{lin['risk_policy_version']}`, brief `{lin['business_brief_version']}`",
        ]
    )

    # DI-F04: Independently rendered plain text (NO Markdown markers or backslash escapes).
    txt_lines = [
        f"CFO BUSINESS BRIEF - {co_txt}",
        f"Company ID: {cid_txt} | FY Start: {fy_str} | Reporting Date: {lin['as_of_date']} | Evaluation Date: {lin['evaluation_date']} | Currency: {lin['currency']}",
        "",
        "1. Executive Financial Summary",
        f"  Reported Cash & Bank: {_fmt_inr_str(liq['reported_cash_and_bank'])}",
        f"  Total Receivables: {_fmt_inr_str(ar['total_outstanding'])} (Confirmed Overdue: {_fmt_inr_str(ar['confirmed_overdue']['total'])})",
        f"  Total Payables: {_fmt_inr_str(ap['total_outstanding'])} (Confirmed Overdue: {_fmt_inr_str(ap['confirmed_overdue']['total'])})",
        f"  Net Trade Exposure (AR - AP): {_fmt_inr_str(wc['net_trade_exposure'])}",
        "",
        "2. Data Quality & Reconciliation",
        f"  Receivables Reconciliation: {dq['ar_reconciliation_status']}",
        f"  Payables Reconciliation: {dq['ap_reconciliation_status']}",
        f"  Historical Staleness (vs evaluation date): {dq['historical_staleness_days']} day(s)",
        f"  Current Staleness (vs UTC {lin['utc_current_date']}): {dq['current_staleness_days']} day(s)",
        f"  Evaluation Mode: {hist_note}{future_note}",
        f"  {dq['reconciliation_note']}",
        "",
        "3. Cash & 7-Day Liquidity",
        f"  Identified 7d Obligations (Overdue + Due Today + Next 7d): {_fmt_inr_str(h7['identified_obligations'])}",
        f"  Scheduled 7d Receivables (not guaranteed inflows): {_fmt_inr_str(h7['scheduled_receivables_in_horizon'])}",
        f"  Cash Coverage (7d): {h7['cash_coverage_pct'] + '%' if h7['cash_coverage_pct'] is not None else 'N/A (zero obligations)'}",
        f"  Indicative 7d Funding Gap: {_fmt_inr_str(h7['indicative_funding_gap'])}",
        "",
        "4. Receivables Intelligence",
        f"  Confirmed Overdue: {_fmt_inr_str(ar['confirmed_overdue']['total'])} ({ar['confirmed_overdue']['count']} item(s))",
        f"  Due Today: {_fmt_inr_str(ar['due_today']['total'])} ({ar['due_today']['count']} item(s))",
        f"  Not Yet Due: {_fmt_inr_str(ar['not_yet_due']['total'])} ({ar['not_yet_due']['count']} item(s))",
        f"  Due Date Unknown (excluded from overdue): {_fmt_inr_str(ar['due_date_unknown']['total'])} ({ar['due_date_unknown']['count']} item(s))",
        f"  Confirmed Aging: 1-30d {_fmt_inr_str(ar['aging_buckets']['1_30']['total'])} | 31-60d {_fmt_inr_str(ar['aging_buckets']['31_60']['total'])} | 61-90d {_fmt_inr_str(ar['aging_buckets']['61_90']['total'])} | 91+d {_fmt_inr_str(ar['aging_buckets']['91_plus']['total'])}",
        f"  {_conc_summary(ar['concentration'], 'Customer', escape_fn=escape_plain_text)}",
        "",
        "5. Payables Intelligence",
        f"  Confirmed Overdue: {_fmt_inr_str(ap['confirmed_overdue']['total'])} ({ap['confirmed_overdue']['count']} item(s))",
        f"  Due Today: {_fmt_inr_str(ap['due_today']['total'])} ({ap['due_today']['count']} item(s))",
        f"  Not Yet Due: {_fmt_inr_str(ap['not_yet_due']['total'])} ({ap['not_yet_due']['count']} item(s))",
        f"  Due Date Unknown (excluded from overdue): {_fmt_inr_str(ap['due_date_unknown']['total'])} ({ap['due_date_unknown']['count']} item(s))",
        f"  Confirmed Aging: 1-30d {_fmt_inr_str(ap['aging_buckets']['1_30']['total'])} | 31-60d {_fmt_inr_str(ap['aging_buckets']['31_60']['total'])} | 61-90d {_fmt_inr_str(ap['aging_buckets']['61_90']['total'])} | 91+d {_fmt_inr_str(ap['aging_buckets']['91_plus']['total'])}",
        f"  {_conc_summary(ap['concentration'], 'Supplier', escape_fn=escape_plain_text)}",
        "",
        "6. Working Capital Exposure",
        f"  Net Trade Exposure: {_fmt_inr_str(wc['net_trade_exposure'])} ({wc['note']})",
        "",
        "7. FYTD Performance",
    ]
    if fytd["available"]:
        txt_lines.extend(
            [
                f"  Income FYTD: {_fmt_inr_str(fytd['income_fytd'])}",
                f"  Expense FYTD: {_fmt_inr_str(fytd['expense_fytd'])}",
                f"  Indicative Surplus/Deficit: {_fmt_inr_str(fytd['indicative_surplus_deficit'])} ({fytd['label']})",
            ]
        )
    else:
        txt_lines.append(f"  {fytd['label']}")

    txt_lines.extend(
        [
            "",
            "8. Statutory Exposure",
            f"  Reported GST Payable: {_fmt_inr_str(stat['gst_payable'])}",
            f"  GST Registration Type: {escape_plain_text(stat['gst_registration_type']) if stat['gst_registration_type'] else 'Not provided'}",
            "",
            "9. Risk Indicators",
        ]
    )
    for r in risks:
        txt_lines.append(f"  [{r['severity'].upper()}] {r['code']}: {escape_plain_text(r['explanation'])}")

    txt_lines.extend(["", "10. Prioritized Management Actions"])
    for a in actions:
        txt_lines.append(f"  [{a['priority'].upper()}] {a['code']}: {escape_plain_text(a['action'])}")

    txt_lines.extend(
        [
            "",
            "11. Limitations & Excluded Metrics",
            f"  {liq['disclaimer']}",
            f"  {dq['unsupported_transactions_note']}",
            f"  {intel['accuracy_disclosure']}",
            "",
            "12. Lineage",
            f"  Workspace ID: {lin['workspace_id']} | Upload ID: {lin['upload_id']} (v{lin['upload_version']})",
            f"  SHA-256: {lin['content_sha256']} | Reporting Date: {lin['as_of_date']} | FY Start: {fy_str} | Eval Date: {lin['evaluation_date']} | UTC Current: {lin['utc_current_date']}",
            f"  Versions: contract {lin['contract_version']}, parser {lin['parser_version']}, engine {lin['intelligence_engine_version']}, risk {lin['risk_policy_version']}, brief {lin['business_brief_version']}",
        ]
    )

    return {
        "lineage": lin,
        "format_version": lin["business_brief_version"],
        "intelligence": intel,
        "markdown": "\n".join(md_lines),
        "plain_text": "\n".join(txt_lines),
    }
