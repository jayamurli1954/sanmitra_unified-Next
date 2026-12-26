"""Formatting and output-escaping helpers (C-05 UTF-8 clean, DI-R07 safe)."""

from __future__ import annotations

import html
import re
from decimal import Decimal, ROUND_HALF_UP

_CENT = Decimal("0.01")
_MD_ESCAPE_RE = re.compile(r"([\\`*_{}\[\]()#+\-.!|>~])")


def dec2(value: Decimal) -> str:
    return f"{value.quantize(_CENT, rounding=ROUND_HALF_UP):.2f}"


def pct2(ratio: Decimal | None) -> str | None:
    if ratio is None:
        return None
    return f"{(ratio * Decimal('100')).quantize(_CENT, rounding=ROUND_HALF_UP):.2f}"


def format_inr(value: Decimal) -> str:
    """Format Decimal as Indian-grouped INR string with clean UTF-8 rupee symbol (C-05)."""
    q = value.quantize(_CENT, rounding=ROUND_HALF_UP)
    sign = "-" if q < 0 else ""
    whole, frac = f"{abs(q):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups: list[str] = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{sign}\u20b9{whole}.{frac}"


def escape_markdown(text: str) -> str:
    """Neutralize Markdown/HTML control characters from untrusted workbook strings (DI-R07)."""
    cleaned = text.replace("\r", " ").replace("\n", " ").strip()
    escaped_html = html.escape(cleaned, quote=True)
    return _MD_ESCAPE_RE.sub(r"\\\1", escaped_html)


def escape_plain_text(text: str) -> str:
    """Strip newlines/control chars from untrusted workbook strings for plain text output."""
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()
