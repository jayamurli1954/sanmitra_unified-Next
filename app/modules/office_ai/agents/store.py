"""Mongo persistence for OfficeMitra agents: configs, runs, uploaded snapshots.

Every document is tenant-scoped; every query filters on ``tenant_id``.

Run claiming is the multi-instance / restart safety net: a scheduled run is keyed
``(tenant_id, agent_key, run_key)`` with a unique index, where ``run_key`` is the
local date. Only the worker that inserts the claim runs the agent, so a restart,
a second Render instance or an overlapping poll never sends a brief twice.
A failed or stale (crashed mid-run) claim may be re-taken, up to MAX_ATTEMPTS.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.db.mongo import get_collection
from app.modules.office_ai.models import new_object_id, serialize_doc, utcnow

CONFIGS_COLLECTION = "officemitra_agent_configs"
RUNS_COLLECTION = "officemitra_agent_runs"
SNAPSHOTS_COLLECTION = "officemitra_agent_snapshots"

MAX_ATTEMPTS = 3
STALE_RUNNING_AFTER = timedelta(minutes=30)

_indexes_ready = False


async def ensure_indexes() -> None:
    global _indexes_ready
    if _indexes_ready:
        return
    await get_collection(CONFIGS_COLLECTION).create_index(
        [("tenant_id", 1), ("agent_key", 1)], unique=True,
    )
    await get_collection(CONFIGS_COLLECTION).create_index([("agent_key", 1), ("enabled", 1)])
    await get_collection(RUNS_COLLECTION).create_index(
        [("tenant_id", 1), ("agent_key", 1), ("run_key", 1)], unique=True,
    )
    await get_collection(RUNS_COLLECTION).create_index([("tenant_id", 1), ("agent_key", 1), ("started_at", -1)])
    await get_collection(SNAPSHOTS_COLLECTION).create_index([("tenant_id", 1)], unique=True)
    _indexes_ready = True


# --------------------------------------------------------------------------- #
# Configs
# --------------------------------------------------------------------------- #

async def get_config(*, tenant_id: str, agent_key: str) -> dict[str, Any] | None:
    await ensure_indexes()
    doc = await get_collection(CONFIGS_COLLECTION).find_one({"tenant_id": tenant_id, "agent_key": agent_key})
    return serialize_doc(doc)


async def save_config(*, tenant_id: str, agent_key: str, values: dict[str, Any], actor: str) -> dict[str, Any]:
    await ensure_indexes()
    now = utcnow()
    doc = await get_collection(CONFIGS_COLLECTION).find_one_and_update(
        {"tenant_id": tenant_id, "agent_key": agent_key},
        {
            "$set": {**values, "updated_at": now, "updated_by": actor},
            "$setOnInsert": {"tenant_id": tenant_id, "agent_key": agent_key, "created_at": now, "created_by": actor},
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return serialize_doc(doc)


async def list_enabled_configs(*, agent_key: str, limit: int = 2000) -> list[dict[str, Any]]:
    await ensure_indexes()
    docs = await get_collection(CONFIGS_COLLECTION).find(
        {"agent_key": agent_key, "enabled": True}
    ).to_list(length=limit)
    return [serialize_doc(d) for d in docs]


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #

async def claim_run(*, tenant_id: str, agent_key: str, run_key: str, trigger: str) -> dict[str, Any] | None:
    """Atomically claim a run slot. Returns the run doc, or None if already taken."""
    await ensure_indexes()
    col = get_collection(RUNS_COLLECTION)
    now = utcnow()
    doc = {
        "_id": new_object_id(),
        "tenant_id": tenant_id,
        "agent_key": agent_key,
        "run_key": run_key,
        "trigger": trigger,
        "status": "running",
        "attempts": 1,
        "started_at": now,
        "finished_at": None,
        "output": None,
        "deliveries": [],
        "error": None,
    }
    try:
        await col.insert_one(doc)
        return serialize_doc(doc)
    except DuplicateKeyError:
        pass
    # Re-take a failed run, or one stuck "running" (process died), within the attempt budget.
    retaken = await col.find_one_and_update(
        {
            "tenant_id": tenant_id,
            "agent_key": agent_key,
            "run_key": run_key,
            "attempts": {"$lt": MAX_ATTEMPTS},
            "$or": [
                {"status": "failed"},
                {"status": "running", "started_at": {"$lt": now - STALE_RUNNING_AFTER}},
            ],
        },
        {
            "$set": {"status": "running", "started_at": now, "trigger": trigger, "error": None},
            "$inc": {"attempts": 1},
        },
        return_document=ReturnDocument.AFTER,
    )
    return serialize_doc(retaken)


async def finish_run(
    *,
    tenant_id: str,
    run_id: str,
    status: str,
    output: dict[str, Any] | None = None,
    deliveries: list[dict[str, Any]] | None = None,
    error: str | None = None,
) -> dict[str, Any] | None:
    from bson import ObjectId

    doc = await get_collection(RUNS_COLLECTION).find_one_and_update(
        {"_id": ObjectId(run_id), "tenant_id": tenant_id},
        {"$set": {
            "status": status,
            "finished_at": utcnow(),
            "output": output,
            "deliveries": deliveries or [],
            "error": error,
        }},
        return_document=ReturnDocument.AFTER,
    )
    return serialize_doc(doc)


async def list_runs(*, tenant_id: str, agent_key: str, limit: int = 20) -> list[dict[str, Any]]:
    await ensure_indexes()
    docs = await get_collection(RUNS_COLLECTION).find(
        {"tenant_id": tenant_id, "agent_key": agent_key},
        {"output.html": 0},
    ).sort("started_at", -1).to_list(length=limit)
    return [serialize_doc(d) for d in docs]


async def latest_successful_run(*, tenant_id: str, agent_key: str) -> dict[str, Any] | None:
    await ensure_indexes()
    doc = await get_collection(RUNS_COLLECTION).find_one(
        {"tenant_id": tenant_id, "agent_key": agent_key, "status": "succeeded"},
        sort=[("finished_at", -1)],
    )
    return serialize_doc(doc)


# --------------------------------------------------------------------------- #
# Uploaded snapshots (the software-agnostic data source)
# --------------------------------------------------------------------------- #

async def save_uploaded_snapshot(
    *, tenant_id: str, snapshot: dict[str, Any], filename: str, actor: str,
) -> dict[str, Any]:
    await ensure_indexes()
    now = utcnow()
    doc = await get_collection(SNAPSHOTS_COLLECTION).find_one_and_update(
        {"tenant_id": tenant_id},
        {"$set": {
            "tenant_id": tenant_id,
            "snapshot": snapshot,
            "filename": filename[:200],
            "uploaded_at": now.isoformat(),
            "uploaded_by": actor,
        }},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return serialize_doc(doc)


async def get_uploaded_snapshot(*, tenant_id: str) -> dict[str, Any] | None:
    await ensure_indexes()
    doc = await get_collection(SNAPSHOTS_COLLECTION).find_one({"tenant_id": tenant_id})
    return serialize_doc(doc)


def as_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None
