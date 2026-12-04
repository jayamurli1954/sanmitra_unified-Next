"""The canonical Business Snapshot every OfficeMitra agent reads.

Agents are deliberately **independent of the accounting software** a business
uses. They never call MitraBooks, Tally, Zoho or QuickBooks directly; a *source
adapter* (see ``sources/``) turns whatever the business keeps its books in into
this one shape, and every agent works only from it. Adding a new accounting
package means writing one adapter — no agent changes.

Shape (all money as 2-dp Decimal strings, all dates ISO ``YYYY-MM-DD``)::

    {
      "source": "mitrabooks" | "upload" | ...,
      "source_label": "MitraBooks (live)",
      "as_of": "2026-12-04",                # date the figures describe
      "financial_year_start": "2026-04-01", # optional
      "cash_and_bank": "125000.00",
      "income_fytd": "900000.00",           # optional
      "expense_fytd": "600000.00",          # optional
      "gst_payable": "18000.00",            # optional
      "gst_registration_type": "regular" | "composition" | "unregistered" | None,
      "receivables": [OpenItem, ...],
      "payables":    [OpenItem, ...],
    }

    OpenItem = {"party": str, "document_no": str, "document_date": iso|None,
                "due_date": iso|None, "outstanding": "1000.00"}

Pure module: no I/O. ``normalize_snapshot`` validates and canonicalises any
adapter's output so agents can trust it.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

_CENT = Decimal("0.01")

GST_REGISTRATION_TYPES = frozenset({"regular", "composition", "unregistered"})

# Hard cap on open items carried per side; a morning brief never needs more and
# it keeps stored run documents small.
MAX_OPEN_ITEMS = 5000


class SnapshotError(ValueError):
    """Raised when a source cannot produce a usable snapshot."""


def to_decimal(value: Any, *, field: str = "amount", required: bool = False) -> Decimal | None:
    """Parse money tolerant of Indian/spreadsheet formatting (commas, ₹, Dr/Cr)."""
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise SnapshotError(f"{field} is required")
        return None
    if isinstance(value, Decimal):
        return value.quantize(_CENT, rounding=ROUND_HALF_UP)
    if isinstance(value, (int, float)):
        return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)
    text = str(value).strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
    sign = Decimal("1")
    lowered = text.lower()
    # Accounting exports often write credit balances as "1,234.00 Cr" or "(1,234.00)".
    if lowered.endswith("cr"):
        sign = Decimal("-1")
        text = text[:-2].strip()
    elif lowered.endswith("dr"):
        text = text[:-2].strip()
    if text.startswith("(") and text.endswith(")"):
        sign = -sign
        text = text[1:-1].strip()
    try:
        return (Decimal(text) * sign).quantize(_CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError) as exc:
        raise SnapshotError(f"{field}: '{value}' is not a valid amount") from exc


def to_iso_date(value: Any, *, field: str = "date") -> str | None:
    """Parse a date from ISO, Indian dd-mm-yyyy / dd/mm/yyyy, dd-Mon-yyyy, or a datetime."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:11].strip(), fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError as exc:
        raise SnapshotError(f"{field}: '{value}' is not a recognised date") from exc


def _money_str(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


_DRCR_SUFFIX = re.compile(r"(dr|cr)\s*$", re.IGNORECASE)


def indian_fy_start(as_of_iso: str) -> str:
    """1 April of the Indian financial year containing ``as_of_iso``."""
    d = date.fromisoformat(as_of_iso)
    year = d.year if d.month >= 4 else d.year - 1
    return date(year, 4, 1).isoformat()


def normalize_open_item(raw: dict[str, Any], *, side: str, index: int) -> dict[str, Any] | None:
    """Canonicalise one receivable/payable row. Returns None for zero/blank rows."""
    where = f"{side}[{index}]"
    raw_amount = raw.get("outstanding")
    outstanding = to_decimal(raw_amount, field=f"{where}.outstanding")
    if outstanding is None or outstanding == 0:
        return None
    # Dr/Cr suffixes are relative to the ledger side: a creditor's normal balance
    # is "Cr" (Tally "Bills Payable"), so on payables Cr means owed and Dr means
    # an advance paid. Flip the sign only when the export carries the suffix.
    if side == "payables" and isinstance(raw_amount, str) and _DRCR_SUFFIX.search(raw_amount):
        outstanding = -outstanding
    # A negative outstanding on the receivable side is an advance/on-account credit;
    # agents treat open items as amounts still to be collected/paid, so keep magnitude
    # and leave advances out of due-date lists.
    if outstanding < 0:
        return None
    party = str(raw.get("party") or "").strip() or "Unnamed party"
    return {
        "party": party[:160],
        "document_no": str(raw.get("document_no") or "").strip()[:80],
        "document_date": to_iso_date(raw.get("document_date"), field=f"{where}.document_date"),
        "due_date": to_iso_date(raw.get("due_date"), field=f"{where}.due_date"),
        "outstanding": _money_str(outstanding),
    }


def normalize_snapshot(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate and canonicalise an adapter's output into the agent contract."""
    if not isinstance(raw, dict):
        raise SnapshotError("snapshot must be an object")
    source = str(raw.get("source") or "").strip()
    if not source:
        raise SnapshotError("snapshot.source is required")
    as_of = to_iso_date(raw.get("as_of"), field="as_of")
    if not as_of:
        raise SnapshotError("as_of is required")
    cash = to_decimal(raw.get("cash_and_bank"), field="cash_and_bank", required=True)

    reg = raw.get("gst_registration_type")
    reg = str(reg).strip().lower() if reg not in (None, "") else None
    if reg is not None and reg not in GST_REGISTRATION_TYPES:
        raise SnapshotError(f"gst_registration_type must be one of {sorted(GST_REGISTRATION_TYPES)}")

    sides: dict[str, list[dict[str, Any]]] = {}
    for side in ("receivables", "payables"):
        rows = raw.get(side) or []
        if not isinstance(rows, list):
            raise SnapshotError(f"{side} must be a list")
        cleaned = []
        for i, row in enumerate(rows[:MAX_OPEN_ITEMS]):
            if not isinstance(row, dict):
                raise SnapshotError(f"{side}[{i}] must be an object")
            item = normalize_open_item(row, side=side, index=i)
            if item is not None:
                cleaned.append(item)
        sides[side] = cleaned

    return {
        "source": source,
        "source_label": str(raw.get("source_label") or source),
        "as_of": as_of,
        "financial_year_start": (
            to_iso_date(raw.get("financial_year_start"), field="financial_year_start")
            or indian_fy_start(as_of)
        ),
        "cash_and_bank": _money_str(cash),
        "income_fytd": _money_str(to_decimal(raw.get("income_fytd"), field="income_fytd")),
        "expense_fytd": _money_str(to_decimal(raw.get("expense_fytd"), field="expense_fytd")),
        "gst_payable": _money_str(to_decimal(raw.get("gst_payable"), field="gst_payable")),
        "gst_registration_type": reg,
        "receivables": sides["receivables"],
        "payables": sides["payables"],
    }
