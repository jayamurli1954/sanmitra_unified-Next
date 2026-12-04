"""Background scheduler for OfficeMitra agents (same pattern as the MandirMitra
seva-reminder worker: an in-process asyncio loop started on app startup).

Every ``POLL_SECONDS`` it looks at enabled agent configs whose local send time has
passed and runs each one for its tenant. Safety:

* Run claiming (``store.claim_run``) makes a scheduled run happen at most once per
  tenant per agent per local day, across restarts and multiple instances.
* The tenant is re-read before each run; if OfficeMitra or the ``agents`` feature
  was switched off, nothing runs.
* ``AGENTS_WORKER_ENABLED=false`` turns the scheduler off entirely.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.core.modules.registry import is_office_ai_agents_enabled
from app.core.tenants.service import get_tenant
from app.db.mongo import get_mongo_client
from app.modules.office_ai.agents import runtime, store

logger = logging.getLogger("officemitra.agents.worker")

POLL_SECONDS = 600  # 10 minutes: sends land within ~10 min of the chosen time

_WORKER_TASK: asyncio.Task | None = None
_STOP_EVENT: asyncio.Event | None = None


def _session_factory():
    try:
        from app.db.postgres import get_session_factory

        return get_session_factory()
    except Exception:
        return None  # ledger unavailable: upload-sourced tenants still run


async def run_due_agents_once(now_utc: datetime | None = None) -> dict[str, Any]:
    now_utc = now_utc or datetime.now(timezone.utc)
    summary = {"checked": 0, "ran": 0, "succeeded": 0, "failed": 0, "skipped": 0}
    session_factory = _session_factory()
    for agent_key in runtime.AGENTS:
        for cfg in await store.list_enabled_configs(agent_key=agent_key):
            summary["checked"] += 1
            if not runtime.is_due(cfg, now_utc):
                continue
            tenant_id = str(cfg.get("tenant_id") or "")
            tenant = await get_tenant(tenant_id) if tenant_id else None
            if not tenant or str(tenant.get("status") or "active") != "active" or not is_office_ai_agents_enabled(
                enabled_modules=tenant.get("enabled_modules") or [],
                office_ai_features=tenant.get("office_ai_features"),
            ):
                summary["skipped"] += 1
                continue
            try:
                run = await runtime.run_agent(
                    tenant_id=tenant_id, tenant=tenant, agent_key=agent_key,
                    trigger="scheduled", deliver=True, session_factory=session_factory, now_utc=now_utc,
                )
            except Exception:
                logger.exception("scheduled agent %s failed for tenant %s", agent_key, tenant_id)
                summary["failed"] += 1
                continue
            if run is None:
                summary["skipped"] += 1  # already claimed today
                continue
            summary["ran"] += 1
            summary["succeeded" if run.get("status") == "succeeded" else "failed"] += 1
    return summary


async def _worker_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            result = await run_due_agents_once()
            if result["ran"]:
                logger.info("Agent scheduler: %s", result)
        except Exception:
            logger.exception("Agent scheduler loop error")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=float(POLL_SECONDS))
        except asyncio.TimeoutError:
            continue


async def start_agents_worker() -> bool:
    global _WORKER_TASK, _STOP_EVENT
    if not get_settings().AGENTS_WORKER_ENABLED:
        logger.info("OfficeMitra agents worker disabled (AGENTS_WORKER_ENABLED=false)")
        return False
    try:
        get_mongo_client()
    except Exception:
        logger.warning("OfficeMitra agents worker skipped: MongoDB not initialized")
        return False
    if _WORKER_TASK and not _WORKER_TASK.done():
        return True
    _STOP_EVENT = asyncio.Event()
    _WORKER_TASK = asyncio.create_task(_worker_loop(_STOP_EVENT), name="officemitra-agents-worker")
    logger.info("OfficeMitra agents worker started (poll every %ds)", POLL_SECONDS)
    return True


async def stop_agents_worker() -> None:
    global _WORKER_TASK, _STOP_EVENT
    task, stop_event = _WORKER_TASK, _STOP_EVENT
    _WORKER_TASK = None
    _STOP_EVENT = None
    if task is None:
        return
    if stop_event is not None:
        stop_event.set()
    try:
        await asyncio.wait_for(task, timeout=10)
    except asyncio.TimeoutError:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
