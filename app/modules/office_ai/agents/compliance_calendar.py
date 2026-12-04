"""Indian statutory compliance calendar for agents (pure, no I/O).

Standard due dates only. The government often extends them by notification, so
every item carries ``note`` telling the reader to check for an extension; no
agent should present these as the final word. All rules live in the tables below
so a changed due date is a one-line edit.

v1 scope: monthly GST filers (QRMP/IFF not modelled), composition dealers,
TDS deposit + quarterly returns, PF/ESI, advance tax.
"""
from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

COMPLIANCE_GROUPS = ("gst", "tds", "payroll", "advance_tax")

DEFAULT_GROUPS = {"gst": True, "tds": True, "payroll": False, "advance_tax": True}

EXTENSION_NOTE = "Standard due date; check for any government extension."

# Monthly returns/payments for period month M, due on <day> of month M+1.
# applies_to: GST registration types the rule applies to (None = any).
_MONTHLY_RULES: tuple[dict[str, Any], ...] = (
    {"key": "gstr1", "group": "gst", "title": "GSTR-1", "day": 11, "applies_to": {"regular"}},
    {"key": "gstr3b", "group": "gst", "title": "GSTR-3B (and GST payment)", "day": 20, "applies_to": {"regular"}},
    {"key": "tds_deposit", "group": "tds", "title": "TDS/TCS deposit", "day": 7, "applies_to": None,
     "march_override": (4, 30)},  # March deductions are due 30 April
    {"key": "pf", "group": "payroll", "title": "PF (EPF) payment and ECR", "day": 15, "applies_to": None},
    {"key": "esi", "group": "payroll", "title": "ESI payment", "day": 15, "applies_to": None},
)

# Quarterly: keyed by quarter-ending month → (due month offset from quarter end, day).
# Indian FY quarters end Jun, Sep, Dec, Mar.
_QUARTERLY_RULES: tuple[dict[str, Any], ...] = (
    {"key": "cmp08", "group": "gst", "title": "CMP-08 (composition tax statement)", "applies_to": {"composition"},
     "due": {6: (7, 18), 9: (10, 18), 12: (1, 18), 3: (4, 18)}},
    {"key": "tds_return", "group": "tds", "title": "TDS returns (24Q/26Q)", "applies_to": None,
     "due": {6: (7, 31), 9: (10, 31), 12: (1, 31), 3: (5, 31)}},
)

# Annual: fixed (month, day) each year.
_ANNUAL_RULES: tuple[dict[str, Any], ...] = (
    {"key": "gstr4", "group": "gst", "title": "GSTR-4 (composition annual return)", "applies_to": {"composition"},
     "dates": ((4, 30),)},
    {"key": "advance_tax", "group": "advance_tax", "title": "Advance tax instalment", "applies_to": None,
     "dates": ((6, 15), (9, 15), (12, 15), (3, 15))},
)

_MONTH_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _safe_date(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta
    return idx // 12, idx % 12 + 1


def _applies(rule: dict[str, Any], reg_type: str | None) -> bool:
    allowed = rule.get("applies_to")
    if allowed is None:
        return True
    # Unknown registration: assume a regular GST filer (the common case).
    return (reg_type or "regular") in allowed


def _item(rule: dict[str, Any], due: date, period: str, as_of: date) -> dict[str, Any]:
    return {
        "key": rule["key"],
        "group": rule["group"],
        "title": rule["title"],
        "period": period,
        "due_date": due.isoformat(),
        "days_left": (due - as_of).days,
        "note": EXTENSION_NOTE,
    }


def upcoming_deadlines(
    *,
    as_of: date,
    lookahead_days: int = 7,
    gst_registration_type: str | None = None,
    groups: dict[str, bool] | None = None,
) -> list[dict[str, Any]]:
    """Deadlines falling within ``[as_of, as_of + lookahead_days]``, soonest first."""
    enabled = {**DEFAULT_GROUPS, **(groups or {})}
    if gst_registration_type == "unregistered":
        enabled["gst"] = False
    end = as_of + timedelta(days=max(0, int(lookahead_days)))
    out: list[dict[str, Any]] = []

    def keep(rule: dict[str, Any]) -> bool:
        return enabled.get(rule["group"], False) and _applies(rule, gst_registration_type)

    # Monthly: look at the periods whose due dates could fall in the window.
    for delta in range(-3, 2):
        py, pm = _add_months(as_of.year, as_of.month, delta)
        dy, dm = _add_months(py, pm, 1)
        for rule in _MONTHLY_RULES:
            if not keep(rule):
                continue
            override = rule.get("march_override")
            if override and pm == 3:
                due = _safe_date(py, override[0], override[1])
            else:
                due = _safe_date(dy, dm, rule["day"])
            if as_of <= due <= end:
                out.append(_item(rule, due, f"{_MONTH_ABBR[pm]} {py}", as_of))

    # Quarterly.
    for delta in range(-6, 2):
        qy, qm = _add_months(as_of.year, as_of.month, delta)
        for rule in _QUARTERLY_RULES:
            if qm not in rule["due"] or not keep(rule):
                continue
            due_month, due_day = rule["due"][qm]
            due_year = qy + 1 if due_month < qm else qy
            due = _safe_date(due_year, due_month, due_day)
            if as_of <= due <= end:
                start_y, start_m = _add_months(qy, qm, -2)
                out.append(_item(rule, due, f"{_MONTH_ABBR[start_m]}–{_MONTH_ABBR[qm]} {qy}", as_of))

    # Annual.
    for year in (as_of.year, as_of.year + 1):
        for rule in _ANNUAL_RULES:
            if not keep(rule):
                continue
            for (m, d) in rule["dates"]:
                due = _safe_date(year, m, d)
                if as_of <= due <= end:
                    out.append(_item(rule, due, str(year), as_of))

    out.sort(key=lambda x: (x["due_date"], x["title"]))
    return out
