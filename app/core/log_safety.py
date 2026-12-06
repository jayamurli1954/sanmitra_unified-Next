"""Helpers for writing request-derived values into log lines safely.

Values that originate from a request (headers such as X-Tenant-ID / X-App-Key,
query strings, uploaded file contents, emails, phone numbers) must not be able
to forge extra log lines, and personal data should not be written in clear.

* ``log_safe`` neutralises CR/LF (log injection) and truncates long values.
* ``mask_email`` / ``mask_phone`` keep just enough to correlate a log line
  with a user without writing the full identifier.
"""
from __future__ import annotations

from typing import Any

_DEFAULT_MAX_LEN = 200


def log_safe(value: Any, max_len: int = _DEFAULT_MAX_LEN) -> str:
    """Return ``value`` as a single-line string suitable for a log message.

    Line breaks are escaped (not dropped) so the original value stays visible,
    other non-printable characters are replaced with ``?`` and the result is
    truncated to ``max_len`` characters.
    """
    if value is None:
        return "None"
    text = str(value)
    if len(text) > max_len:
        text = text[:max_len] + "..."
    text = "".join(ch if (ch.isprintable() or ch in "\r\n") else "?" for ch in text)
    return text.replace("\r", "\\r").replace("\n", "\\n")


def mask_email(value: Any) -> str:
    """Mask an email for logs: ``john.doe@example.com`` -> ``jo***@example.com``."""
    text = str(value or "").strip()
    if not text:
        return ""
    local, sep, domain = text.partition("@")
    if not sep:
        return log_safe(_mask_tail(text))
    visible = local[:2] if len(local) > 2 else local[:1]
    return log_safe(f"{visible}***@{domain}", max_len=120)


def mask_phone(value: Any) -> str:
    """Mask a phone number for logs, keeping only the last four digits."""
    text = str(value or "").strip()
    if not text:
        return ""
    return log_safe(_mask_tail(text), max_len=40)


def _mask_tail(text: str, keep: int = 4) -> str:
    if len(text) <= keep:
        return "*" * len(text)
    return "*" * (len(text) - keep) + text[-keep:]
