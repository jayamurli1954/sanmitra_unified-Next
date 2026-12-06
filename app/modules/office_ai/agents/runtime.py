"""OfficeMitra agent runtime: registry, config, runner and schedule.

An *agent* is a registered spec with a ``run`` coroutine that turns a canonical
Business Snapshot into an output (``brief`` dict + ``text`` + ``html``). The
runtime owns everything around it, identical for every agent:

1. **Config** per tenant (enabled, send time, data source, channels, recipients).
2. **Snapshot** from the tenant's data source (MitraBooks live or an upload
   from any accounting software) — agents never see where the data came from.
3. **Claim → run → deliver → record**, with a once-per-local-day claim for
   scheduled runs so nothing is ever sent twice.

Times are India Standard Time (fixed +05:30 offset; avoids a tzdata dependency).
"""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Awaitable, Callable

from app.core.log_safety import log_safe
from app.modules.office_ai.agents import compliance_calendar, delivery, morning_brief, store
from app.modules.office_ai.agents.snapshot import SnapshotError
from app.modules.office_ai.agents.sources import DATA_SOURCES, resolve_snapshot

_logger = logging.getLogger("officemitra.agents.runtime")

IST = timezone(timedelta(hours=5, minutes=30), name="IST")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


@dataclass(frozen=True)
class AgentSpec:
    key: str
    name: str
    description: str
    audience: str
    run: Callable[..., Awaitable[dict[str, Any]]]
    default_options: dict[str, Any]


# --------------------------------------------------------------------------- #
# Morning Brief agent binding
# --------------------------------------------------------------------------- #

async def _run_morning_brief(*, snapshot: dict[str, Any], as_of: date, options: dict[str, Any],
                             organisation_name: str, narrate: bool) -> dict[str, Any]:
    lookahead = int(options.get("lookahead_days") or morning_brief.DEFAULT_LOOKAHEAD_DAYS)
    deadlines = compliance_calendar.upcoming_deadlines(
        as_of=as_of,
        lookahead_days=lookahead,
        gst_registration_type=snapshot.get("gst_registration_type"),
        groups=options.get("compliance") or {},
    )
    brief = morning_brief.assemble_morning_brief(
        snapshot=snapshot, as_of=as_of, deadlines=deadlines,
        lookahead_days=lookahead, organisation_name=organisation_name,
    )
    brief["narrative"] = await morning_brief.narrate_morning_brief(brief) if narrate else None
    brief["prompt_version"] = morning_brief.PROMPT_VERSION
    text = morning_brief.render_text(brief)
    return {
        "brief": brief,
        "text": text,
        "html": morning_brief.render_html(brief),
        "share_link": morning_brief.whatsapp_link(text),
        "subject": f"Morning Brief — {as_of.strftime('%d %b %Y')}",
        "whatsapp_link_builder": morning_brief.whatsapp_link,
    }


AGENTS: dict[str, AgentSpec] = {
    morning_brief.AGENT_KEY: AgentSpec(
        key=morning_brief.AGENT_KEY,
        name="Morning Brief",
        description="Every morning: cash and bank, money to collect and pay, overdue bills, "
                    "and GST/TDS/payroll deadlines for the week — with today's top actions.",
        audience="Owners, business leaders, CAs (per client)",
        run=_run_morning_brief,
        default_options={
            "lookahead_days": morning_brief.DEFAULT_LOOKAHEAD_DAYS,
            "compliance": dict(compliance_calendar.DEFAULT_GROUPS),
        },
    ),
}


def get_agent(agent_key: str) -> AgentSpec:
    spec = AGENTS.get(agent_key)
    if spec is None:
        raise KeyError(agent_key)
    return spec


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #

DEFAULT_SEND_TIME = "08:00"


def default_config(agent_key: str) -> dict[str, Any]:
    spec = get_agent(agent_key)
    return {
        "agent_key": agent_key,
        "enabled": False,
        "send_time": DEFAULT_SEND_TIME,
        "data_source": "auto",
        "channels": {"email": True, "whatsapp": True},
        "email_recipients": [],
        "whatsapp_numbers": [],
        "options": {**spec.default_options, "compliance": dict(spec.default_options.get("compliance") or {})},
    }


def merge_config(agent_key: str, stored: dict[str, Any] | None) -> dict[str, Any]:
    cfg = default_config(agent_key)
    if not stored:
        return cfg
    for key in ("enabled", "send_time", "data_source", "email_recipients", "whatsapp_numbers"):
        if key in stored and stored[key] is not None:
            cfg[key] = stored[key]
    cfg["channels"].update(stored.get("channels") or {})
    opts = stored.get("options") or {}
    cfg["options"].update({k: v for k, v in opts.items() if k != "compliance"})
    cfg["options"]["compliance"].update(opts.get("compliance") or {})
    for meta in ("id", "updated_at", "updated_by"):
        if meta in stored:
            cfg[meta] = stored[meta]
    return cfg


def validate_config_values(values: dict[str, Any]) -> dict[str, Any]:
    """Validate user-editable config; returns the cleaned values to store."""
    clean: dict[str, Any] = {}
    if "enabled" in values:
        clean["enabled"] = bool(values["enabled"])
    if "send_time" in values:
        send_time = str(values["send_time"] or "").strip()
        if not _TIME_RE.match(send_time):
            raise ValueError("send_time must be HH:MM (24-hour, India time)")
        clean["send_time"] = send_time
    if "data_source" in values:
        if values["data_source"] not in DATA_SOURCES:
            raise ValueError(f"data_source must be one of {list(DATA_SOURCES)}")
        clean["data_source"] = values["data_source"]
    if "channels" in values:
        ch = values["channels"] or {}
        clean["channels"] = {"email": bool(ch.get("email")), "whatsapp": bool(ch.get("whatsapp"))}
    if "email_recipients" in values:
        emails = [str(e).strip().lower() for e in (values["email_recipients"] or []) if str(e).strip()]
        bad = [e for e in emails if not delivery._EMAIL_RE.match(e)]
        if bad:
            raise ValueError(f"invalid email address: {bad[0]}")
        clean["email_recipients"] = emails[: delivery.MAX_RECIPIENTS]
    if "whatsapp_numbers" in values:
        numbers = []
        for n in values["whatsapp_numbers"] or []:
            digits = "".join(ch for ch in str(n) if ch.isdigit())
            if not digits:
                continue
            if len(digits) < 10 or len(digits) > 13:
                raise ValueError(f"invalid WhatsApp number: {n}")
            numbers.append(digits)
        clean["whatsapp_numbers"] = numbers[: delivery.MAX_RECIPIENTS]
    if "options" in values:
        opts = values["options"] or {}
        clean_opts: dict[str, Any] = {}
        if "lookahead_days" in opts:
            lookahead = int(opts["lookahead_days"])
            if not 1 <= lookahead <= 31:
                raise ValueError("lookahead_days must be between 1 and 31")
            clean_opts["lookahead_days"] = lookahead
        if "compliance" in opts:
            comp = opts["compliance"] or {}
            clean_opts["compliance"] = {
                g: bool(comp[g]) for g in compliance_calendar.COMPLIANCE_GROUPS if g in comp
            }
        clean["options"] = clean_opts
    return clean


# --------------------------------------------------------------------------- #
# Schedule
# --------------------------------------------------------------------------- #

def local_now(now_utc: datetime | None = None) -> datetime:
    return (now_utc or datetime.now(timezone.utc)).astimezone(IST)


def is_due(config: dict[str, Any], now_utc: datetime) -> bool:
    """True once today's local send time has passed (claiming prevents repeats)."""
    if not config.get("enabled"):
        return False
    match = _TIME_RE.match(str(config.get("send_time") or DEFAULT_SEND_TIME))
    if not match:
        return False
    now_local = local_now(now_utc)
    return now_local.time() >= time(int(match.group(1)), int(match.group(2)))


def scheduled_run_key(now_utc: datetime) -> str:
    return local_now(now_utc).date().isoformat()


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #

async def run_agent(
    *,
    tenant_id: str,
    tenant: dict[str, Any],
    agent_key: str,
    trigger: str,
    deliver: bool,
    session_factory=None,
    now_utc: datetime | None = None,
    narrate: bool = True,
) -> dict[str, Any] | None:
    """Run one agent for one tenant. Returns the finished run, or None when a
    scheduled slot was already claimed by another worker."""
    spec = get_agent(agent_key)
    now_utc = now_utc or datetime.now(timezone.utc)
    as_of = local_now(now_utc).date()
    run_key = scheduled_run_key(now_utc) if trigger == "scheduled" else f"{trigger}:{uuid.uuid4().hex}"

    run = await store.claim_run(tenant_id=tenant_id, agent_key=agent_key, run_key=run_key, trigger=trigger)
    if run is None:
        return None

    config = merge_config(agent_key, await store.get_config(tenant_id=tenant_id, agent_key=agent_key))
    try:
        snapshot = await resolve_snapshot(
            tenant_id=tenant_id, tenant=tenant, data_source=config["data_source"],
            as_of=as_of, session_factory=session_factory,
        )
        result = await spec.run(
            snapshot=snapshot, as_of=as_of, options=config["options"],
            organisation_name=str(tenant.get("display_name") or ""),
            narrate=narrate,
        )
        deliveries = [{"channel": "in_app", "ok": True, "detail": "stored"}]
        if deliver:
            deliveries = await delivery.deliver(
                config=config, subject=result["subject"], text_body=result["text"],
                html_body=result["html"], whatsapp_link_builder=result["whatsapp_link_builder"],
            )
        output = {k: v for k, v in result.items() if k != "whatsapp_link_builder"}
        return await store.finish_run(tenant_id=tenant_id, run_id=run["id"], status="succeeded",
                                      output=output, deliveries=deliveries)
    except SnapshotError as exc:
        return await store.finish_run(tenant_id=tenant_id, run_id=run["id"], status="failed", error=str(exc))
    except Exception as exc:
        _logger.exception("agent %s failed for tenant %s", log_safe(agent_key), log_safe(tenant_id))
        return await store.finish_run(tenant_id=tenant_id, run_id=run["id"], status="failed",
                                      error=f"internal error ({type(exc).__name__})")
