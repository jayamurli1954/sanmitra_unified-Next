"""ADR-018 OfficeMitra AI agents routes (kept separate from office_ai/router.py).

Agents are software-agnostic: they read a canonical Business Snapshot from the
tenant's data source — MitraBooks live, or an Excel export from any accounting
software uploaded here. Gated by the opt-in ``office_ai.agents`` feature.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response

from app.core.modules.dependencies import require_enabled_module, require_enabled_module_feature
from app.core.modules.registry import is_office_ai_agents_enabled
from app.modules.office_ai.agents import runtime, store
from app.modules.office_ai.agents.snapshot import SnapshotError, normalize_snapshot
from app.modules.office_ai.agents.sources import describe_sources
from app.modules.office_ai.agents.sources import upload as upload_source
from app.modules.office_ai.agents.worker import _session_factory

router = APIRouter(prefix="/officemitra", tags=["officemitra-agents"])

_FEATURE = require_enabled_module_feature("office_ai", "agents")


def _tenant_id(ctx: dict) -> str:
    return str((ctx.get("tenant") or {}).get("tenant_id") or (ctx.get("user") or {}).get("tenant_id") or "").strip()


def _actor(ctx: dict) -> str:
    user = ctx.get("user") or {}
    return str(user.get("sub") or user.get("user_id") or user.get("id") or "").strip() or "unknown"


def agents_ping_fields(tenant: dict) -> dict:
    return {
        "agents_enabled": is_office_ai_agents_enabled(
            enabled_modules=tenant.get("enabled_modules") or [],
            office_ai_features=tenant.get("office_ai_features"),
        ),
        "adr_018": "accepted",
    }


def _require_agent(agent_key: str) -> runtime.AgentSpec:
    try:
        return runtime.get_agent(agent_key)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown agent: {agent_key}") from None


def _run_summary(run: dict | None) -> dict | None:
    if not run:
        return None
    return {
        "id": run.get("id"),
        "trigger": run.get("trigger"),
        "status": run.get("status"),
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "error": run.get("error"),
        "deliveries": [{k: v for k, v in d.items() if k != "link"} for d in (run.get("deliveries") or [])],
    }


async def _upload_status(tenant_id: str) -> dict | None:
    doc = await store.get_uploaded_snapshot(tenant_id=tenant_id)
    if not doc:
        return None
    snap = doc.get("snapshot") or {}
    return {
        "filename": doc.get("filename"),
        "uploaded_at": doc.get("uploaded_at"),
        "source_label": snap.get("source_label"),
        "as_of": snap.get("as_of"),
        "receivables": len(snap.get("receivables") or []),
        "payables": len(snap.get("payables") or []),
    }


@router.get("/agents/status")
async def agents_status(ctx: dict = Depends(require_enabled_module("office_ai"))) -> dict:
    return agents_ping_fields(ctx.get("tenant") or {})


@router.get("/agents")
async def list_agents(ctx: dict = Depends(_FEATURE)) -> dict:
    tenant_id = _tenant_id(ctx)
    items = []
    for spec in runtime.AGENTS.values():
        stored = await store.get_config(tenant_id=tenant_id, agent_key=spec.key)
        runs = await store.list_runs(tenant_id=tenant_id, agent_key=spec.key, limit=1)
        items.append({
            "key": spec.key,
            "name": spec.name,
            "description": spec.description,
            "audience": spec.audience,
            "config": runtime.merge_config(spec.key, stored),
            "last_run": _run_summary(runs[0] if runs else None),
        })
    return {
        "items": items,
        "data_sources": describe_sources(ctx.get("tenant") or {}),
        "upload": await _upload_status(tenant_id),
        "timezone": "Asia/Kolkata (IST)",
    }


@router.put("/agents/{agent_key}/config")
async def update_agent_config(
    agent_key: str,
    payload: dict[str, Any] = Body(...),
    ctx: dict = Depends(_FEATURE),
) -> dict:
    _require_agent(agent_key)
    try:
        values = runtime.validate_config_values(payload or {})
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    tenant_id = _tenant_id(ctx)
    if "options" in values:
        # Merge partial options onto what is stored so one toggle does not reset the rest.
        current = runtime.merge_config(agent_key, await store.get_config(tenant_id=tenant_id, agent_key=agent_key))
        merged = dict(current["options"])
        merged["compliance"] = {**current["options"].get("compliance", {}), **values["options"].pop("compliance", {})}
        merged.update(values["options"])
        values["options"] = merged
    stored = await store.save_config(tenant_id=tenant_id, agent_key=agent_key, values=values, actor=_actor(ctx))
    return {"config": runtime.merge_config(agent_key, stored)}


@router.post("/agents/{agent_key}/run")
async def run_agent_now(
    agent_key: str,
    deliver: bool = Query(default=False, description="Also send to the configured email/WhatsApp recipients"),
    ctx: dict = Depends(_FEATURE),
) -> dict:
    _require_agent(agent_key)
    run = await runtime.run_agent(
        tenant_id=_tenant_id(ctx), tenant=ctx.get("tenant") or {}, agent_key=agent_key,
        trigger="manual", deliver=deliver, session_factory=_session_factory(),
    )
    if run is None:  # manual run keys are unique; defensive only
        raise HTTPException(status_code=409, detail="A run is already in progress")
    return {"run": run}


@router.get("/agents/{agent_key}/runs")
async def list_agent_runs(
    agent_key: str,
    limit: int = Query(default=20, ge=1, le=100),
    ctx: dict = Depends(_FEATURE),
) -> dict:
    _require_agent(agent_key)
    runs = await store.list_runs(tenant_id=_tenant_id(ctx), agent_key=agent_key, limit=limit)
    return {"items": [_run_summary(r) for r in runs]}


@router.get("/agents/{agent_key}/latest")
async def latest_agent_output(agent_key: str, ctx: dict = Depends(_FEATURE)) -> dict:
    _require_agent(agent_key)
    run = await store.latest_successful_run(tenant_id=_tenant_id(ctx), agent_key=agent_key)
    return {"run": run}


@router.get("/agents-data/template")
async def download_snapshot_template(ctx: dict = Depends(_FEATURE)) -> Response:
    return Response(
        content=upload_source.build_template_workbook(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="officemitra-books-summary-template.xlsx"'},
    )


@router.post("/agents-data/upload")
async def upload_snapshot(
    file: UploadFile = File(...),
    software: str = Form(default=""),
    ctx: dict = Depends(_FEATURE),
) -> dict:
    content = await file.read(upload_source.MAX_UPLOAD_BYTES + 1)
    try:
        snapshot = normalize_snapshot(upload_source.parse_workbook(content, software=software))
    except SnapshotError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    tenant_id = _tenant_id(ctx)
    await store.save_uploaded_snapshot(
        tenant_id=tenant_id, snapshot=snapshot, filename=file.filename or "upload.xlsx", actor=_actor(ctx),
    )
    return {"upload": await _upload_status(tenant_id)}
