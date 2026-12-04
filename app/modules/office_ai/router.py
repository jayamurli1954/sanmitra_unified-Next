from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.modules.dependencies import require_enabled_module, require_enabled_module_feature
from app.core.modules.registry import (
    is_office_ai_mis_enabled,
    is_office_ai_mis_export_enabled,
    is_office_ai_mis_import_enabled,
    is_office_ai_mis_live_mitrabooks_enabled,
    is_office_ai_mis_pack_enabled,
    is_office_ai_workflows_enabled,
    is_office_ai_writeback_enabled,
)
from app.db.postgres import get_async_session
from app.modules.office_ai import schemas
from app.modules.office_ai.actions import list_action_descriptors, list_registered_actions
from app.modules.office_ai.ai import metrics as ai_metrics
from app.modules.office_ai.connectors.manager import list_registered_connectors
from app.modules.office_ai.policy import PolicyDeniedError, evaluate_policy
from app.modules.office_ai.policy.types import PolicyContext
from app.modules.office_ai.services import (
    brief_service,
    calendar_service,
    email_service,
    meeting_notes_service,
    mis_export,
    mis_service,
    mis_store,
    notification_service,
    proposal_service,
    task_service,
    workflow_service,
)
from app.modules.office_ai.documents_router import documents_ping_fields
from app.modules.office_ai.review_router import review_ping_fields
from app.modules.office_ai.agents_router import agents_ping_fields
from app.modules.office_ai.services.mis_excel_import import parse_mis_excel

router = APIRouter(prefix="/officemitra", tags=["officemitra"])


def _tenant_id(ctx: dict) -> str:
    return str((ctx.get("tenant") or {}).get("tenant_id") or (ctx.get("user") or {}).get("tenant_id") or "").strip()


def _tenant_modules(ctx: dict) -> list:
    tenant = ctx.get("tenant") or {}
    return list(tenant.get("enabled_modules") or [])


def _tenant_office_features(ctx: dict) -> list | None:
    tenant = ctx.get("tenant") or {}
    features = tenant.get("office_ai_features")
    return list(features) if features is not None else None


def _mis_capability_flags(tenant: dict) -> dict[str, bool]:
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    return {
        "mis": is_office_ai_mis_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        ),
        "import": is_office_ai_mis_import_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        ),
        "live_mitrabooks": is_office_ai_mis_live_mitrabooks_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        ),
        "export": is_office_ai_mis_export_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        ),
    }


def _enabled_mis_packs(tenant: dict) -> list[str]:
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    return [
        str(item["pack_key"])
        for item in mis_service.list_pack_catalog()
        if is_office_ai_mis_pack_enabled(
            str(item["pack_key"]),
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
    ]


def _actor_id(user: dict) -> str:
    return str(user.get("sub") or user.get("user_id") or user.get("id") or "").strip() or "unknown"


@router.get("/ping")
async def ping(ctx: dict = Depends(require_enabled_module("office_ai"))) -> dict:
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    workflows = is_office_ai_workflows_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    mis_flags = _mis_capability_flags(tenant)
    show_actions = writeback or workflows
    payload = {
        "ok": True,
        "module": "office_ai",
        "tenant_id": _tenant_id(ctx),
        "app_key": ctx.get("app_key"),
        "features": ["tasks", "email", "brief", "calendar", "meeting_notes", "notifications", "writeback", "workflows", "mis", "review", "documents", "agents"],
        "writeback_enabled": writeback,
        "workflows_enabled": workflows,
        "mis_enabled": mis_flags["mis"],
        "mis_capabilities": {
            "import": mis_flags["import"],
            "live_mitrabooks": mis_flags["live_mitrabooks"],
            "export": mis_flags["export"],
        },
        "policy_engine": True,
        "adr_014": "accepted",
        "registered_actions": list_registered_actions() if show_actions else [],
        "action_descriptors": list_action_descriptors() if show_actions else [],
        "connectors": list_registered_connectors(),
        "metrics": ai_metrics.snapshot(),
    }
    payload.update(review_ping_fields(tenant))
    payload.update(documents_ping_fields(tenant))
    payload.update(agents_ping_fields(tenant))
    return payload


@router.get("/actions")
async def list_actions(ctx: dict = Depends(require_enabled_module("office_ai"))) -> dict:
    """Action Registry health probe (ADR-008). Full descriptors when writeback or workflows is on."""
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    workflows = is_office_ai_workflows_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    show = writeback or workflows
    return {
        "registered_actions": list_registered_actions() if show else [],
        "action_descriptors": list_action_descriptors() if show else [],
        "writeback_enabled": writeback,
        "workflows_enabled": workflows,
    }


@router.get("/actions/{action_type}")
async def get_action_descriptor(
    action_type: str,
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    """Capability Descriptor probe for one registered action (ADR-008 → ADR-012)."""
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    workflows = is_office_ai_workflows_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    if not (writeback or workflows):
        raise HTTPException(
            status_code=403,
            detail="Enable office_ai.writeback or office_ai.workflows to inspect action descriptors",
        )
    key = str(action_type or "").strip().lower()
    for item in list_action_descriptors():
        if str(item.get("action_type") or "").strip().lower() == key:
            caps = item.get("capabilities") or {}
            return {
                "action_type": item.get("action_type"),
                "target_module": item.get("target_module"),
                "description": item.get("description"),
                "requires_confirmation": caps.get("requires_confirmation"),
                "requires_maker_checker": caps.get("requires_maker_checker"),
                "risk_level": caps.get("risk_level"),
                "capabilities": caps,
            }
    raise HTTPException(status_code=404, detail=f"Unknown action_type: {action_type}")


@router.get("/mis/status")
async def mis_status(ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis"))) -> dict:
    """ADR-014 — MIS capability flags, catalog, and recent pack instances."""
    tenant = ctx.get("tenant") or {}
    enabled_modules = list(tenant.get("enabled_modules") or [])
    office_ai_features = _tenant_office_features(ctx)
    mis_flags = _mis_capability_flags(tenant)
    return await mis_service.get_mis_status(
        tenant_id=_tenant_id(ctx),
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
        mis_flags=mis_flags,
        enabled_packs=_enabled_mis_packs(tenant),
    )


@router.get("/mis/pack-catalog")
async def list_mis_pack_catalog(ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis"))) -> dict:
    """Metric pack definitions with per-tenant pack enablement (ADR-014)."""
    tenant = ctx.get("tenant") or {}
    catalog = mis_service.list_pack_catalog()
    enabled = set(_enabled_mis_packs(tenant))
    items = [{**item, "enabled_for_tenant": item["pack_key"] in enabled} for item in catalog]
    return {"items": items, "count": len(items)}


@router.get("/mis/packs")
async def list_mis_packs(
    period: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    """Tenant MIS pack instances (draft/reconciled/exported)."""
    try:
        items = await mis_store.list_packs(
            tenant_id=_tenant_id(ctx),
            period=period,
            status=status,
            limit=limit,
        )
    except mis_store.MISStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"items": items, "count": len(items)}


@router.post("/mis/packs")
async def create_mis_pack(
    payload: schemas.MISPackCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    """Create a draft MIS pack for a period (ADR-014 step 2)."""
    try:
        item = await mis_store.create_pack_draft(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            pack_key=payload.pack_key,
            period=payload.period,
            ingestion_path=payload.ingestion_path,
            revision=payload.revision,
            supersedes_pack_id=payload.supersedes_pack_id,
        )
    except mis_store.MISStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": item}


@router.get("/mis/packs/{pack_id}")
async def get_mis_pack(
    pack_id: str,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    item = await mis_store.get_pack(tenant_id=_tenant_id(ctx), pack_id=pack_id)
    if item is None:
        raise HTTPException(status_code=404, detail="MIS pack not found")
    return {"item": item}


@router.get("/mis/packs/{pack_id}/facts")
async def list_mis_pack_facts(
    pack_id: str,
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    try:
        items = await mis_store.list_facts(
            tenant_id=_tenant_id(ctx),
            pack_id=pack_id,
            entity_type=entity_type,
            limit=limit,
        )
    except mis_store.MISPackNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mis_store.MISStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"items": items, "count": len(items)}


@router.post("/mis/packs/{pack_id}/facts")
async def insert_mis_pack_facts(
    pack_id: str,
    payload: schemas.MISFactsInsertRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    try:
        result = await mis_store.insert_facts(
            tenant_id=_tenant_id(ctx),
            pack_id=pack_id,
            user=ctx["user"],
            facts=[fact.model_dump() for fact in payload.facts],
        )
    except mis_store.MISPackNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except mis_store.MISImmutableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except mis_store.MISStoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.post("/mis/packs/{pack_id}/import/excel")
async def import_mis_pack_excel(
    pack_id: str,
    file: UploadFile = File(...),
    persist: bool = Query(default=False),
    sheet_name: str | None = Query(default=None),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    """
    Step 3: import & validate SanMitra CA MIS template Excel.

    - Always returns `validation_report`.
    - If `persist=true`, inserts only valid rows (partial success allowed).
    """
    tenant = ctx.get("tenant") or {}
    if not is_office_ai_mis_import_enabled(
        enabled_modules=tenant.get("enabled_modules") or [],
        office_ai_features=tenant.get("office_ai_features"),
    ):
        raise HTTPException(status_code=403, detail="Enable office_ai.mis.import for Excel import")

    tenant_id = _tenant_id(ctx)
    user = ctx["user"]

    # Parse + validate (does not touch Mongo).
    try:
        facts_preview, validation_report = parse_mis_excel(
            file=file,
            sheet_name=sheet_name,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Excel parse failed: {type(exc).__name__}") from exc

    inserted = 0
    if persist:
        try:
            insert_res = await mis_store.insert_facts(
                tenant_id=tenant_id,
                pack_id=pack_id,
                user=user,
                facts=facts_preview,
            )
            inserted = int(insert_res.get("inserted") or 0)
        except mis_store.MISImmutableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except mis_store.MISPackNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except mis_store.MISStoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "pack_id": pack_id,
        "persist": persist,
        "validation_report": validation_report,
        "facts_previewed": len(facts_preview),
        "inserted": inserted,
    }


@router.post("/mis/packs/{pack_id}/reconcile")
async def reconcile_mis_pack(
    pack_id: str,
    payload: schemas.MISPackReconcileRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    """
    Maker-submit reconcile request for ADR-014 immutability.

    This routes through Proposal → Confirm/Policy → (optional checker approval) → Action Executor,
    so "who reviews" and "when" are enforced by ADR-012 maker-checker policy.
    """
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")

    try:
        proposals = await proposal_service.create_proposals(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            action_type="reconcile_mis_pack",
            items=[
                {
                    "payload": {
                        "pack_id": pack_id,
                        "data_quality_score": payload.data_quality_score,
                        "data_quality_breakdown": payload.data_quality_breakdown,
                    }
                }
            ],
            source_feature="mis.reconcile",
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
            prompt_version=None,
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not create reconcile proposal: {type(exc).__name__}") from exc

    proposal_id = str((proposals[0] or {}).get("id") or "").strip()
    if not proposal_id:
        raise HTTPException(status_code=500, detail="Proposal id missing after reconcile proposal creation")

    confirm_res = await proposal_service.confirm_proposal(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        proposal_id=proposal_id,
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    return confirm_res or {"proposal_id": proposal_id}


@router.post("/mis/packs/{pack_id}/export")
async def export_mis_pack(
    pack_id: str,
    payload: schemas.MISPackExportRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> dict:
    """
    Request MIS export for a reconciled pack (ADR-014).

    Routes through Proposal → Confirm/Policy → (PPT: checker approval) → Action Executor.
    Requires office_ai.mis.export in addition to office_ai.mis.
    """
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    if not is_office_ai_mis_export_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        raise HTTPException(status_code=403, detail="Enable office_ai.mis.export for MIS exports")

    try:
        action_type = mis_export.action_type_for_format(payload.format)
    except mis_export.MISExportError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    try:
        proposals = await proposal_service.create_proposals(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            action_type=action_type,
            items=[{"payload": {"pack_id": pack_id, "export_format": payload.format}}],
            source_feature="mis.export",
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not create export proposal: {type(exc).__name__}") from exc

    proposal_id = str((proposals[0] or {}).get("id") or "").strip()
    if not proposal_id:
        raise HTTPException(status_code=500, detail="Proposal id missing after export proposal creation")

    confirm_res = await proposal_service.confirm_proposal(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        proposal_id=proposal_id,
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    return confirm_res or {"proposal_id": proposal_id, "export_format": payload.format}


@router.get("/mis/exports/{artifact_id}/download")
async def download_mis_export_artifact(
    artifact_id: str,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "mis")),
) -> Response:
    """Download a generated MIS export artifact (tenant-scoped)."""
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    if not is_office_ai_mis_export_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    ):
        raise HTTPException(status_code=403, detail="Enable office_ai.mis.export for MIS exports")

    artifact = await mis_store.get_export_artifact(
        tenant_id=_tenant_id(ctx),
        artifact_id=artifact_id,
        include_content=True,
    )
    if artifact is None:
        raise HTTPException(status_code=404, detail="Export artifact not found")

    filename = str(artifact.get("filename") or "mis-export.bin")
    content_type = str(artifact.get("content_type") or "application/octet-stream")
    content = artifact.get("content") or b""
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/tasks")
async def list_tasks(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "tasks")),
) -> dict:
    items = await task_service.list_tasks(tenant_id=_tenant_id(ctx), status=status, limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/tasks")
async def create_task(
    payload: schemas.TaskCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "tasks")),
) -> dict:
    item = await task_service.create_task(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        title=payload.title,
        notes=payload.notes,
        due_date=payload.due_date,
        status=payload.status,
        source="manual",
    )
    return {"item": item}


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: str,
    payload: schemas.TaskUpdateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "tasks")),
) -> dict:
    item = await task_service.update_task(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        task_id=task_id,
        updates=payload.model_dump(exclude_unset=True),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"item": item}


@router.post("/tasks/generate")
async def generate_tasks(
    payload: schemas.TaskGenerateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "tasks")),
) -> dict:
    tenant = ctx.get("tenant") or {}
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=tenant.get("enabled_modules") or [],
        office_ai_features=tenant.get("office_ai_features"),
    )
    try:
        return await task_service.generate_and_optionally_persist(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            text=payload.text,
            persist=payload.persist,
            writeback_enabled=writeback,
            enabled_modules=tenant.get("enabled_modules") or [],
            office_ai_features=tenant.get("office_ai_features"),
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=exc.decision.to_dict()) from exc


@router.get("/proposals")
async def list_proposals(
    status: str | None = Query(default="pending"),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    mis = is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    if not (writeback or mis):
        raise HTTPException(status_code=403, detail="Enable office_ai.writeback or office_ai.mis to use proposals")
    items = await proposal_service.list_proposals(
        tenant_id=_tenant_id(ctx),
        status=status,
        limit=limit,
    )
    return {"items": items, "count": len(items)}


@router.post("/proposals/{proposal_id}/confirm")
async def confirm_proposal(
    proposal_id: str,
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    try:
        tenant = ctx.get("tenant") or {}
        enabled_modules = tenant.get("enabled_modules") or []
        office_ai_features = tenant.get("office_ai_features")
        writeback = is_office_ai_writeback_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
        mis = is_office_ai_mis_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
        if not (writeback or mis):
            raise HTTPException(status_code=403, detail="Enable office_ai.writeback or office_ai.mis to confirm proposals")

        result = await proposal_service.confirm_proposal(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            proposal_id=proposal_id,
            enabled_modules=_tenant_modules(ctx),
            office_ai_features=_tenant_office_features(ctx),
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=exc.decision.to_dict()) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return result


@router.post("/proposals/{proposal_id}/approve")
async def approve_proposal(
    proposal_id: str,
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    try:
        tenant = ctx.get("tenant") or {}
        enabled_modules = tenant.get("enabled_modules") or []
        office_ai_features = tenant.get("office_ai_features")
        writeback = is_office_ai_writeback_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
        mis = is_office_ai_mis_enabled(
            enabled_modules=enabled_modules,
            office_ai_features=office_ai_features,
        )
        if not (writeback or mis):
            raise HTTPException(status_code=403, detail="Enable office_ai.writeback or office_ai.mis to approve proposals")

        result = await proposal_service.approve_proposal(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            proposal_id=proposal_id,
            enabled_modules=_tenant_modules(ctx),
            office_ai_features=_tenant_office_features(ctx),
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=exc.decision.to_dict()) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return result


@router.post("/proposals/{proposal_id}/dismiss")
async def dismiss_proposal(
    proposal_id: str,
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    tenant = ctx.get("tenant") or {}
    enabled_modules = tenant.get("enabled_modules") or []
    office_ai_features = tenant.get("office_ai_features")
    writeback = is_office_ai_writeback_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    mis = is_office_ai_mis_enabled(
        enabled_modules=enabled_modules,
        office_ai_features=office_ai_features,
    )
    if not (writeback or mis):
        raise HTTPException(status_code=403, detail="Enable office_ai.writeback or office_ai.mis to dismiss proposals")
    item = await proposal_service.dismiss_proposal(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        proposal_id=proposal_id,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return {"item": item}


@router.post("/policy/evaluate")
async def evaluate_action_policy(
    payload: schemas.PolicyEvaluateRequest,
    ctx: dict = Depends(require_enabled_module("office_ai")),
) -> dict:
    user = ctx["user"]
    decision = evaluate_policy(
        PolicyContext(
            tenant_id=_tenant_id(ctx),
            actor_id=_actor_id(user),
            actor_roles=[str(user.get("role") or "").strip().lower()] if user.get("role") else [],
            action_type=payload.action_type,
            target_module=payload.target_module,
            intent=payload.intent,
            enabled_modules=_tenant_modules(ctx),
            office_ai_features=_tenant_office_features(ctx) or [],
            required_feature=payload.required_feature,
            proposal_id=payload.proposal_id,
            maker_id=payload.maker_id,
            checker_id=payload.checker_id,
            allow_self_approval=payload.allow_self_approval,
            approval_expiry_hours=payload.approval_expiry_hours,
        )
    )
    return {"decision": decision.to_dict()}


@router.get("/workflows/templates")
async def list_workflow_templates(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    items = await workflow_service.list_templates(tenant_id=_tenant_id(ctx), limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/workflows/templates")
async def create_workflow_template(
    payload: schemas.WorkflowTemplateCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    try:
        item = await workflow_service.create_template(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            name=payload.name,
            description=payload.description,
            template_key=payload.template_key,
            continue_on_failure=payload.continue_on_failure,
            steps=[step.model_dump() for step in payload.steps],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": item}


@router.get("/workflows/templates/{template_id}")
async def get_workflow_template(
    template_id: str,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    item = await workflow_service.get_template(tenant_id=_tenant_id(ctx), template_id=template_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow template not found")
    return {"item": item}


@router.get("/workflows/runs")
async def list_workflow_runs(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    items = await workflow_service.list_runs(tenant_id=_tenant_id(ctx), limit=limit)
    return {"items": items, "count": len(items)}


@router.get("/workflows/runs/{run_id}")
async def get_workflow_run(
    run_id: str,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    item = await workflow_service.get_run(tenant_id=_tenant_id(ctx), run_id=run_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return {"item": item}


@router.post("/workflows/runs")
async def start_workflow_run(
    payload: schemas.WorkflowRunStartRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "workflows")),
) -> dict:
    try:
        result = await workflow_service.start_run(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            template_id=payload.template_id,
            trigger_source=payload.trigger_source,
            idempotency_key=payload.idempotency_key,
            proposal_id=payload.proposal_id,
            enabled_modules=_tenant_modules(ctx),
            office_ai_features=_tenant_office_features(ctx),
        )
    except PolicyDeniedError as exc:
        raise HTTPException(status_code=403, detail=exc.decision.to_dict()) from exc
    except ValueError as exc:
        detail = str(exc)
        status = 404 if "not found" in detail.lower() else 400
        raise HTTPException(status_code=status, detail=detail) from exc
    return result


@router.get("/emails")
async def list_emails(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "email")),
) -> dict:
    items = await email_service.list_emails(tenant_id=_tenant_id(ctx), limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/emails")
async def create_email(
    payload: schemas.EmailCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "email")),
) -> dict:
    item = await email_service.create_email(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        raw_text=payload.raw_text,
    )
    return {"item": item}


@router.post("/emails/summarize")
async def summarize_email(
    payload: schemas.EmailSummarizeRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "email")),
) -> dict:
    return await email_service.summarize_and_optionally_persist(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        raw_text=payload.raw_text,
        persist=payload.persist,
        create_tasks=payload.create_tasks,
    )


@router.get("/briefs/today")
async def today_brief(ctx: dict = Depends(require_enabled_module_feature("office_ai", "brief"))) -> dict:
    item = await brief_service.get_today_brief(tenant_id=_tenant_id(ctx))
    return {"item": item}


@router.post("/briefs/generate")
async def generate_brief(
    payload: schemas.BriefGenerateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "brief")),
    session: AsyncSession = Depends(get_async_session),
) -> dict:
    return await brief_service.generate_brief(
        tenant_id=_tenant_id(ctx),
        app_key=ctx["app_key"],
        tenant=ctx["tenant"],
        user=ctx["user"],
        session=session,
        include_tasks=payload.include_tasks,
        include_emails=payload.include_emails,
        include_calendar=payload.include_calendar,
        include_meeting_notes=payload.include_meeting_notes,
    )


@router.get("/calendar/events")
async def list_calendar_events(
    day: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "calendar")),
) -> dict:
    items = await calendar_service.list_events(tenant_id=_tenant_id(ctx), day=day, limit=limit)
    return {"items": items, "count": len(items)}


@router.get("/calendar/today")
async def calendar_today(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "calendar")),
) -> dict:
    items = await calendar_service.list_today_events(tenant_id=_tenant_id(ctx), limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/calendar/events")
async def create_calendar_event(
    payload: schemas.CalendarEventCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "calendar")),
) -> dict:
    try:
        item = await calendar_service.create_event(
            tenant_id=_tenant_id(ctx),
            user=ctx["user"],
            title=payload.title,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            location=payload.location,
            raw_text=payload.raw_text,
            source="manual",
            linked_note_id=payload.linked_note_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"item": item}


@router.patch("/calendar/events/{event_id}")
async def update_calendar_event(
    event_id: str,
    payload: schemas.CalendarEventUpdateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "calendar")),
) -> dict:
    item = await calendar_service.update_event(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        event_id=event_id,
        updates=payload.model_dump(exclude_unset=True),
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Calendar event not found")
    return {"item": item}


@router.post("/calendar/parse")
async def parse_calendar(
    payload: schemas.CalendarParseRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "calendar")),
) -> dict:
    return await calendar_service.parse_and_optionally_persist(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        raw_text=payload.raw_text,
        persist=payload.persist,
    )


@router.get("/meeting-notes")
async def list_meeting_notes(
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "meeting_notes")),
) -> dict:
    items = await meeting_notes_service.list_meeting_notes(tenant_id=_tenant_id(ctx), limit=limit)
    return {"items": items, "count": len(items)}


@router.post("/meeting-notes")
async def create_meeting_note(
    payload: schemas.MeetingNoteCreateRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "meeting_notes")),
) -> dict:
    item = await meeting_notes_service.create_meeting_note(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        raw_text=payload.raw_text,
        linked_event_id=payload.linked_event_id,
    )
    return {"item": item}


@router.post("/meeting-notes/summarize")
async def summarize_meeting_notes(
    payload: schemas.MeetingNoteSummarizeRequest,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "meeting_notes")),
) -> dict:
    return await meeting_notes_service.summarize_and_optionally_persist(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        raw_text=payload.raw_text,
        persist=payload.persist,
        create_tasks=payload.create_tasks,
        linked_event_id=payload.linked_event_id,
    )


@router.get("/notifications")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "notifications")),
) -> dict:
    return await notification_service.list_notifications(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        unread_only=unread_only,
        limit=limit,
    )


@router.patch("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    ctx: dict = Depends(require_enabled_module_feature("office_ai", "notifications")),
) -> dict:
    item = await notification_service.mark_read(
        tenant_id=_tenant_id(ctx),
        user=ctx["user"],
        notification_id=notification_id,
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"item": item}
