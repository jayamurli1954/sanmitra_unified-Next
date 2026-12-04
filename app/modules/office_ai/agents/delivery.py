"""Delivery channels for agent output.

* ``in_app``   — always: the run document itself is what the Agents tab shows.
* ``email``    — sent automatically through the platform SMTP relay.
* ``whatsapp`` — v1 is click-to-send: a wa.me link per configured number, opened
                 from the Agents tab (no WhatsApp Business API key needed, same
                 approach as MandirMitra reminders). An API provider can replace
                 ``_whatsapp`` later without touching agents.
"""
from __future__ import annotations

import asyncio
import re
import smtplib
from email.message import EmailMessage
from typing import Any

from app.config import get_settings

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_RECIPIENTS = 10


def _send_email_sync(*, to_email: str, subject: str, html_body: str, text_body: str) -> None:
    settings = get_settings()
    from_header = settings.SMTP_FROM_EMAIL
    if settings.SMTP_FROM_NAME:
        from_header = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_header
    msg["To"] = to_email
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    if settings.SMTP_USE_SSL:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as smtp:
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls()
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(msg)


def _mask_email(address: str) -> str:
    local, _, domain = address.partition("@")
    return f"{local[:2]}***@{domain}"


async def _email(*, recipients: list[str], subject: str, html_body: str, text_body: str) -> list[dict[str, Any]]:
    settings = get_settings()
    results: list[dict[str, Any]] = []
    for address in recipients[:MAX_RECIPIENTS]:
        address = str(address or "").strip().lower()
        if not _EMAIL_RE.match(address):
            results.append({"channel": "email", "to": address, "ok": False, "detail": "invalid address"})
            continue
        if not settings.SMTP_HOST:
            results.append({"channel": "email", "to": _mask_email(address), "ok": False, "detail": "email is not configured on the server"})
            continue
        try:
            await asyncio.to_thread(_send_email_sync, to_email=address, subject=subject,
                                    html_body=html_body, text_body=text_body)
            results.append({"channel": "email", "to": _mask_email(address), "ok": True, "detail": "sent"})
        except Exception as exc:  # never fail the run because one mailbox bounced
            results.append({"channel": "email", "to": _mask_email(address), "ok": False, "detail": type(exc).__name__})
    return results


def _whatsapp(*, numbers: list[str], text: str, link_builder) -> list[dict[str, Any]]:
    results = []
    for number in numbers[:MAX_RECIPIENTS]:
        digits = "".join(ch for ch in str(number or "") if ch.isdigit())
        if len(digits) < 10:
            results.append({"channel": "whatsapp", "to": number, "ok": False, "detail": "invalid number"})
            continue
        results.append({
            "channel": "whatsapp", "to": f"***{digits[-4:]}", "ok": True,
            "detail": "click_to_send", "link": link_builder(text, digits),
        })
    return results


async def deliver(
    *,
    config: dict[str, Any],
    subject: str,
    text_body: str,
    html_body: str,
    whatsapp_link_builder,
) -> list[dict[str, Any]]:
    channels = config.get("channels") or {}
    out: list[dict[str, Any]] = [{"channel": "in_app", "ok": True, "detail": "stored"}]
    if channels.get("email") and config.get("email_recipients"):
        out += await _email(recipients=list(config["email_recipients"]), subject=subject,
                            html_body=html_body, text_body=text_body)
    if channels.get("whatsapp") and config.get("whatsapp_numbers"):
        out += _whatsapp(numbers=list(config["whatsapp_numbers"]), text=text_body, link_builder=whatsapp_link_builder)
    return out
