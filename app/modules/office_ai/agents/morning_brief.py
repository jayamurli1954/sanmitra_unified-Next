"""Morning Brief agent — the owner's daily 8 a.m. money + compliance summary.

Software-agnostic: reads only the canonical Business Snapshot (see
``snapshot.py``), so it works the same for MitraBooks, Tally, Zoho, QuickBooks
or a spreadsheet.

Same contract as Financial Health / Cash Flow Forecast: **every figure is
computed deterministically from the snapshot; the optional AI note only rewrites
already-computed aggregates into prose and never introduces a number.** Privacy:
the AI note receives aggregates and deadline titles only — no party names, bill
numbers or contact details leave the platform.

``assemble_morning_brief`` is pure (unit tested). Renderers turn it into
WhatsApp-style text and an HTML email.
"""
from __future__ import annotations

import html
import json
import logging
from datetime import date
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx

from app.config import get_settings

_logger = logging.getLogger(__name__)

AGENT_KEY = "morning_brief"
PROMPT_VERSION = "morning_brief@1.0.0"

DEFAULT_LOOKAHEAD_DAYS = 7
TOP_N = 5
STALE_UPLOAD_DAYS = 3
_DAYS_PER_MONTH = Decimal("30.44")
_WHATSAPP_TEXT_LIMIT = 1800


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #

def _d(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else 0))
    except Exception:
        return Decimal("0")


def format_inr(value: Any) -> str:
    """Indian digit grouping, whole rupees: 1234567.8 → '₹12,34,568'."""
    amount = _d(value).quantize(Decimal("1"))
    sign = "-" if amount < 0 else ""
    digits = str(abs(int(amount)))
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}₹{digits}"


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return date.fromisoformat(iso).strftime("%d %b")
    except ValueError:
        return iso


# --------------------------------------------------------------------------- #
# Assembly (pure)
# --------------------------------------------------------------------------- #

def _reference_date(item: dict[str, Any]) -> date | None:
    ref = item.get("due_date") or item.get("document_date")
    try:
        return date.fromisoformat(ref) if ref else None
    except ValueError:
        return None


def _classify(items: list[dict[str, Any]], *, as_of: date, lookahead_days: int) -> dict[str, Any]:
    overdue, due_today, due_soon = [], [], []
    total = Decimal("0")
    for it in items:
        amount = _d(it.get("outstanding"))
        total += amount
        ref = _reference_date(it)
        if ref is None:
            continue
        days = (ref - as_of).days
        row = {
            "party": it.get("party"),
            "document_no": it.get("document_no"),
            "due_date": ref.isoformat(),
            "amount": str(amount),
        }
        if days < 0:
            overdue.append({**row, "days_overdue": -days})
        elif days == 0:
            due_today.append(row)
        elif days <= lookahead_days:
            due_soon.append({**row, "days_left": days})

    def _sum(rows):
        return sum((_d(r["amount"]) for r in rows), Decimal("0"))

    overdue.sort(key=lambda r: _d(r["amount"]), reverse=True)
    due_today.sort(key=lambda r: _d(r["amount"]), reverse=True)
    due_soon.sort(key=lambda r: (r["due_date"], -_d(r["amount"])))
    return {
        "total": str(total),
        "count": len(items),
        "overdue_total": str(_sum(overdue)),
        "overdue_count": len(overdue),
        "overdue_over_90_total": str(sum((_d(r["amount"]) for r in overdue if r["days_overdue"] > 90), Decimal("0"))),
        "due_today_total": str(_sum(due_today)),
        "due_today": due_today[:TOP_N],
        "due_soon_total": str(_sum(due_soon)),
        "due_soon_count": len(due_soon),
        "due_soon": due_soon[:TOP_N],
        "top_overdue": overdue[:TOP_N],
    }


def _cash_cover(snapshot: dict[str, Any], as_of: date) -> dict[str, Any] | None:
    """Months of average expense the cash balance covers (needs FYTD expense + FY start)."""
    expense = snapshot.get("expense_fytd")
    fy_start = snapshot.get("financial_year_start")
    if expense in (None, "") or not fy_start:
        return None
    try:
        start = date.fromisoformat(fy_start)
    except ValueError:
        return None
    months = max(Decimal((as_of - start).days + 1) / _DAYS_PER_MONTH, Decimal("1"))
    monthly_expense = _d(expense) / months
    if monthly_expense <= 0:
        return None
    income = snapshot.get("income_fytd")
    monthly_net = (_d(income) - _d(expense)) / months if income not in (None, "") else None
    cover = (_d(snapshot.get("cash_and_bank")) / monthly_expense).quantize(Decimal("0.1"))
    return {
        "avg_monthly_expense": str(monthly_expense.quantize(Decimal("0.01"))),
        "avg_monthly_net": str(monthly_net.quantize(Decimal("0.01"))) if monthly_net is not None else None,
        "months_of_expenses_covered": str(cover),
    }


def assemble_morning_brief(
    *,
    snapshot: dict[str, Any],
    as_of: date,
    deadlines: list[dict[str, Any]],
    lookahead_days: int = DEFAULT_LOOKAHEAD_DAYS,
    organisation_name: str = "",
) -> dict[str, Any]:
    cash = _d(snapshot.get("cash_and_bank"))
    money_in = _classify(snapshot.get("receivables") or [], as_of=as_of, lookahead_days=lookahead_days)
    money_out = _classify(snapshot.get("payables") or [], as_of=as_of, lookahead_days=lookahead_days)
    cover = _cash_cover(snapshot, as_of)
    gst_payable = snapshot.get("gst_payable")

    # Payments falling due now: already overdue + due today + due within the window.
    payments_needed = _d(money_out["overdue_total"]) + _d(money_out["due_today_total"]) + _d(money_out["due_soon_total"])
    collections_expected = _d(money_in["due_today_total"]) + _d(money_in["due_soon_total"])

    # Data freshness — matters for uploads, which can go stale.
    stale_days = None
    try:
        snap_date = date.fromisoformat(snapshot.get("as_of"))
        stale_days = (as_of - snap_date).days
    except (TypeError, ValueError):
        pass

    alerts: list[dict[str, str]] = []
    if cash <= 0:
        alerts.append({"severity": "danger", "title": "Cash balance is zero or negative",
                       "message": f"Cash and bank stands at {format_inr(cash)}."})
    if payments_needed > cash and payments_needed > 0:
        alerts.append({"severity": "warning", "title": "Payments due exceed cash",
                       "message": f"{format_inr(payments_needed)} is overdue or due within {lookahead_days} days "
                                  f"against {format_inr(cash)} in cash and bank."})
    if _d(money_in["overdue_over_90_total"]) > 0:
        alerts.append({"severity": "warning", "title": "Receivables over 90 days",
                       "message": f"{format_inr(money_in['overdue_over_90_total'])} has been due for more than 90 days."})
    if cover and _d(cover["months_of_expenses_covered"]) < 1:
        alerts.append({"severity": "warning", "title": "Cash covers less than a month",
                       "message": f"Cash covers about {cover['months_of_expenses_covered']} months of average expenses."})
    if stale_days is not None and stale_days > STALE_UPLOAD_DAYS:
        alerts.append({"severity": "info", "title": "Figures may be out of date",
                       "message": f"The data is from {_fmt_date(snapshot.get('as_of'))} ({stale_days} days old). "
                                  f"Upload a fresh export for an accurate brief."})
    for dl in deadlines:
        if dl["days_left"] <= 1:
            when = "today" if dl["days_left"] == 0 else "tomorrow"
            alerts.append({"severity": "warning", "title": f"{dl['title']} due {when}",
                           "message": f"For {dl['period']}, due {_fmt_date(dl['due_date'])}. {dl['note']}"})

    # Deterministic "today's focus": the three most useful actions.
    focus: list[str] = []
    if money_in["top_overdue"]:
        top = money_in["top_overdue"][0]
        focus.append(f"Follow up with {top['party']} for {format_inr(top['amount'])} "
                     f"({top['days_overdue']} days overdue).")
    if payments_needed > 0:
        focus.append(f"Keep {format_inr(payments_needed)} ready for supplier payments that are overdue or due this week.")
    if deadlines:
        dl = deadlines[0]
        focus.append(f"{dl['title']} for {dl['period']} is due {_fmt_date(dl['due_date'])}.")
    if not focus:
        focus.append("Nothing urgent today: no overdue items, payments or filings in the next week.")

    headline = (
        f"Cash and bank {format_inr(cash)}. "
        f"To collect: {format_inr(money_in['total'])} ({format_inr(money_in['overdue_total'])} overdue). "
        f"To pay: {format_inr(money_out['total'])} ({format_inr(payments_needed)} due within {lookahead_days} days)."
    )

    return {
        "agent_key": AGENT_KEY,
        "organisation_name": organisation_name,
        "brief_date": as_of.isoformat(),
        "data_as_of": snapshot.get("as_of"),
        "data_age_days": stale_days,
        "source": snapshot.get("source"),
        "source_label": snapshot.get("source_label"),
        "lookahead_days": lookahead_days,
        "headline": headline,
        "cash_and_bank": str(cash),
        "gst_payable": gst_payable,
        "cash_cover": cover,
        "money_in": money_in,
        "money_out": money_out,
        "collections_expected": str(collections_expected),
        "payments_needed": str(payments_needed),
        "deadlines": deadlines,
        "alerts": alerts,
        "focus": focus,
        "assumptions": [
            "Figures come from your books as of the date shown; the AI note never changes them.",
            "Bills with no due date are aged from their bill date.",
            "Statutory dates are the standard due dates; check for any government extension.",
        ],
    }


# --------------------------------------------------------------------------- #
# AI note (optional, gated, aggregates only)
# --------------------------------------------------------------------------- #

_NARRATION_SYSTEM_PROMPT = (
    "You are a friendly CFO assistant for an Indian small business. You are given a JSON "
    "snapshot of today's cash, collections, payments and filing deadlines, all already "
    "computed from the company's books. Write ONE short paragraph (at most 60 words) telling "
    "the owner what matters most today and why. CRITICAL RULES: use ONLY the numbers given — "
    "never invent, estimate or add up figures yourself. Quote amounts exactly as provided. "
    "Do not give tax or legal advice. Plain English, no headings, no bullet points."
)


def build_narration_prompt(brief: dict[str, Any]) -> str:
    """Aggregates + deadline titles only: no party names, bill numbers or contacts."""
    mi, mo = brief["money_in"], brief["money_out"]
    snapshot = {
        "cash_and_bank": format_inr(brief["cash_and_bank"]),
        "to_collect_total": format_inr(mi["total"]),
        "overdue_receivables": format_inr(mi["overdue_total"]),
        "overdue_receivable_bills": mi["overdue_count"],
        "receivables_over_90_days": format_inr(mi["overdue_over_90_total"]),
        "collections_due_this_week": format_inr(brief["collections_expected"]),
        "to_pay_total": format_inr(mo["total"]),
        "payments_needed_this_week_incl_overdue": format_inr(brief["payments_needed"]),
        "months_of_expenses_covered_by_cash": (brief.get("cash_cover") or {}).get("months_of_expenses_covered"),
        "deadlines": [{"title": d["title"], "period": d["period"], "due": _fmt_date(d["due_date"])}
                      for d in brief.get("deadlines", [])],
        "alerts": [a["title"] for a in brief.get("alerts", [])],
    }
    return ("Today's snapshot (all figures already computed from the books):\n\n"
            + json.dumps(snapshot, ensure_ascii=False, indent=2)
            + "\n\nWrite the note now.")


async def narrate_morning_brief(brief: dict[str, Any]) -> str | None:
    settings = get_settings()
    if not settings.AGENTS_AI_ENABLED:
        return None
    api_key = settings.ANTHROPIC_API_KEY
    if not api_key:
        return None
    body = {
        "model": settings.AGENTS_AI_MODEL,
        "max_tokens": settings.AGENTS_AI_MAX_TOKENS,
        "temperature": 0.3,
        "system": _NARRATION_SYSTEM_PROMPT,
        "messages": [{"role": "user", "content": build_narration_prompt(brief)}],
    }
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(f"{settings.ANTHROPIC_API_BASE.rstrip('/')}/messages",
                                         headers=headers, json=body)
        if response.status_code >= 400:
            _logger.error("morning_brief narration http_error status=%d", response.status_code)
            return None
        content = response.json().get("content") or []
        text = "\n".join(str(p.get("text") or "") for p in content
                         if isinstance(p, dict) and p.get("type") == "text").strip()
        return text or None
    except Exception as exc:
        _logger.warning("morning_brief narration failed: %s", type(exc).__name__)
        return None


# --------------------------------------------------------------------------- #
# Renderers
# --------------------------------------------------------------------------- #

def _row_line(row: dict[str, Any], suffix: str) -> str:
    return f"• {row['party']} — {format_inr(row['amount'])} {suffix}".rstrip()


def _bills(count: Any) -> str:
    return "1 bill" if str(count) == "1" else f"{count} bills"


def render_text(brief: dict[str, Any]) -> str:
    """WhatsApp-friendly plain text (*bold* markers)."""
    mi, mo = brief["money_in"], brief["money_out"]
    org = f" — {brief['organisation_name']}" if brief.get("organisation_name") else ""
    lines = [f"*Morning Brief{org}*", f"{_fmt_date(brief['brief_date'])} · data as of {_fmt_date(brief['data_as_of'])}", ""]
    if brief.get("narrative"):
        lines += [brief["narrative"], ""]
    lines.append(f"*Cash and bank:* {format_inr(brief['cash_and_bank'])}")
    cover = brief.get("cash_cover")
    if cover:
        lines.append(f"Covers ~{cover['months_of_expenses_covered']} months of expenses")
    if brief.get("gst_payable") not in (None, ""):
        lines.append(f"GST payable: {format_inr(brief['gst_payable'])}")

    lines += ["", f"*To collect:* {format_inr(mi['total'])} ({_bills(mi['count'])})"]
    if _d(mi["overdue_total"]) > 0:
        lines.append(f"Overdue: {format_inr(mi['overdue_total'])} ({_bills(mi['overdue_count'])})")
    for row in mi["top_overdue"][:3]:
        lines.append(_row_line(row, f"· {row['days_overdue']}d overdue"))
    for row in mi["due_today"][:3]:
        lines.append(_row_line(row, "· due today"))

    lines += ["", f"*To pay:* {format_inr(mo['total'])} ({_bills(mo['count'])})"]
    lines.append(f"Due within {brief['lookahead_days']} days (incl. overdue): {format_inr(brief['payments_needed'])}")
    for row in mo["top_overdue"][:2]:
        lines.append(_row_line(row, f"· {row['days_overdue']}d overdue"))
    for row in (mo["due_today"] + mo["due_soon"])[:3]:
        when = "today" if row["due_date"] == brief["brief_date"] else _fmt_date(row["due_date"])
        lines.append(_row_line(row, f"· due {when}"))

    if brief["deadlines"]:
        lines += ["", "*Deadlines this week:*"]
        for dl in brief["deadlines"][:5]:
            lines.append(f"• {dl['title']} ({dl['period']}) — {_fmt_date(dl['due_date'])}")

    lines += ["", "*Today's focus:*"] + [f"{i}. {f}" for i, f in enumerate(brief["focus"], 1)]
    lines += ["", f"_Source: {brief.get('source_label') or brief.get('source')}. Advisory only._"]
    return "\n".join(lines)


def whatsapp_link(text: str, phone: str | None = None) -> str:
    """Click-to-send wa.me link (no WhatsApp API key needed)."""
    body = text if len(text) <= _WHATSAPP_TEXT_LIMIT else text[: _WHATSAPP_TEXT_LIMIT - 1] + "…"
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) == 10:  # bare Indian mobile → add country code
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(body)}"


def render_html(brief: dict[str, Any]) -> str:
    """Self-contained HTML email (inline styles only)."""
    e = html.escape
    mi, mo = brief["money_in"], brief["money_out"]

    def when(row: dict[str, Any]) -> str:
        if row.get("days_overdue"):
            return f"{row['days_overdue']}d overdue"
        if row["due_date"] == brief["brief_date"]:
            return "due today"
        return f"due {_fmt_date(row['due_date'])}"

    def table(rows: list[dict[str, Any]]) -> str:
        if not rows:
            return "<p style='color:#666;margin:4px 0;'>None.</p>"
        body = "".join(
            f"<tr><td style='padding:4px 8px;border-bottom:1px solid #eee;'>{e(str(r['party']))}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #eee;'>{e(str(r.get('document_no') or ''))}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #eee;text-align:right;'>{e(format_inr(r['amount']))}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #eee;'>{e(when(r))}</td></tr>"
            for r in rows
        )
        return ("<table style='width:100%;border-collapse:collapse;font-size:13px;'>"
                "<tr style='background:#f5f7fa;'><th align='left' style='padding:4px 8px;'>Party</th>"
                "<th align='left' style='padding:4px 8px;'>Bill</th><th align='right' style='padding:4px 8px;'>Amount</th>"
                f"<th align='left' style='padding:4px 8px;'>When</th></tr>{body}</table>")

    alert_colors = {"danger": "#c62828", "warning": "#e65100", "info": "#1565c0"}
    alerts = "".join(
        f"<p style='margin:4px 0;border-left:4px solid {alert_colors.get(a['severity'], '#666')};padding:4px 10px;'>"
        f"<strong>{e(a['title'])}</strong> — {e(a['message'])}</p>"
        for a in brief["alerts"]
    )
    deadlines = "".join(
        f"<li>{e(d['title'])} ({e(d['period'])}) — <strong>{e(_fmt_date(d['due_date']))}</strong></li>"
        for d in brief["deadlines"]
    ) or "<li>No statutory deadlines in the next week.</li>"
    focus = "".join(f"<li>{e(f)}</li>" for f in brief["focus"])
    narrative = (f"<p style='background:#f3f6ff;padding:10px 12px;border-radius:6px;'>{e(brief['narrative'])}</p>"
                 if brief.get("narrative") else "")
    cover = brief.get("cash_cover")
    cover_line = (f"<div style='color:#555;font-size:13px;'>Covers ~{e(cover['months_of_expenses_covered'])} months of average expenses</div>"
                  if cover else "")
    org = e(brief.get("organisation_name") or "")

    return (
        "<!DOCTYPE html><html><body style='font-family:Arial,sans-serif;background:#f4f5f7;margin:0;padding:16px;'>"
        "<div style='max-width:640px;margin:0 auto;background:#fff;border-radius:10px;overflow:hidden;'>"
        "<div style='background:#1f3a68;color:#fff;padding:16px 20px;'>"
        f"<div style='font-size:20px;font-weight:bold;'>Morning Brief{(' — ' + org) if org else ''}</div>"
        f"<div style='font-size:13px;opacity:.85;'>{e(_fmt_date(brief['brief_date']))} · data as of "
        f"{e(_fmt_date(brief['data_as_of']))} · {e(str(brief.get('source_label') or ''))}</div></div>"
        "<div style='padding:16px 20px;'>"
        f"{narrative}"
        f"<div style='font-size:22px;font-weight:bold;'>{e(format_inr(brief['cash_and_bank']))}</div>"
        f"<div style='color:#555;font-size:13px;'>Cash and bank</div>{cover_line}"
        f"{alerts}"
        "<h3 style='margin:18px 0 6px;'>Today's focus</h3>"
        f"<ol style='margin:0;padding-left:20px;'>{focus}</ol>"
        f"<h3 style='margin:18px 0 6px;'>To collect — {e(format_inr(mi['total']))} "
        f"<span style='font-weight:normal;color:#c62828;font-size:14px;'>({e(format_inr(mi['overdue_total']))} overdue)</span></h3>"
        f"{table((mi['top_overdue'] + mi['due_today'] + mi['due_soon'])[:TOP_N + 2])}"
        f"<h3 style='margin:18px 0 6px;'>To pay — {e(format_inr(brief['payments_needed']))} due within {brief['lookahead_days']} days</h3>"
        f"{table((mo['top_overdue'] + mo['due_today'] + mo['due_soon'])[:TOP_N + 2])}"
        "<h3 style='margin:18px 0 6px;'>Deadlines this week</h3>"
        f"<ul style='margin:0;padding-left:20px;'>{deadlines}</ul>"
        "</div><div style='background:#f5f5f5;padding:10px 20px;font-size:11px;color:#777;'>"
        "Sent by OfficeMitra AI agents. Figures are computed from your books; advisory only, not tax or legal advice. "
        "Statutory dates are standard due dates — check for extensions.</div></div></body></html>"
    )
