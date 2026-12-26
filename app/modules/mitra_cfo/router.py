"""MitraCFO FastAPI router (`/api/v1/cfo/*`).

Read-only CFO intelligence, hardened `.xlsx` ingestion, ERP live-read sync,
and deterministic analytics gated by `mitra_cfo` module entitlement.
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.modules.dependencies import require_enabled_module
from app.db.postgres import get_async_session
from app.modules.mitra_cfo import erp_sync, service
from app.modules.mitra_cfo.engine.capex_corpfina import compute_capex_appraisal
from app.modules.mitra_cfo.engine.cost_strategy import compute_cvp_analysis
from app.modules.mitra_cfo.engine.risk_growth import ExposureItem, compute_concentration_hhi
from app.modules.mitra_cfo.ingestion.isolated_parser import parse_workbook_isolated
from app.modules.mitra_cfo.ingestion.schemas import build_snapshot_v1
from app.modules.mitra_cfo.ingestion.workbook_security import (
    WorkbookSecurityError,
    validate_xlsx_bytes,
)

router = APIRouter(
    prefix="/cfo",
    tags=["mitra-cfo"],
    dependencies=[Depends(require_enabled_module("mitra_cfo"))],
)


def _sanitize_filename(raw_name: str | None) -> str:
    base = os.path.basename(str(raw_name or "workbook.xlsx")).strip()
    cleaned = "".join(ch if (ch.isalnum() or ch in {".", "_", "-"}) else "_" for ch in base)
    return cleaned[:200] or "workbook.xlsx"


def _tenant_id_of(user: Any) -> str:
    if isinstance(user, dict):
        return str(user.get("tenant_id") or "")
    return str(getattr(user, "tenant_id", "") or "")


def _user_id_of(user: Any) -> str | None:
    if isinstance(user, dict):
        val = user.get("user_id") or user.get("id") or user.get("sub")
        return str(val) if val is not None else None
    val = getattr(user, "id", None) or getattr(user, "user_id", None)
    return str(val) if val is not None else None


class ErpSyncRequest(BaseModel):
    company_name: str = Field(min_length=1, max_length=200)
    accounting_entity_id: str = Field(default="primary", min_length=1, max_length=100)
    as_of: date | None = None


class SimulateRunwayRequest(BaseModel):
    current_cash: str | float | int = "0"
    monthly_revenue: str | float | int = "0"
    monthly_opex: str | float | int = "0"
    overdue_ar: str | float | int = "0"
    delta_monthly_opex: str | float | int = "0"
    ar_collection_pct: str | float | int = "0"
    mom_revenue_growth_pct: str | float | int = "0"
    horizon_months: int = Field(default=12, ge=1, le=36)
    currency: str = Field(default="INR", min_length=3, max_length=8)
    snapshot_id: str | None = None


class CvpRequest(BaseModel):
    selling_price_per_unit: str | float | int
    variable_cost_per_unit: str | float | int
    fixed_costs: str | float | int
    current_units: str | float | int | None = None


class CapexRequest(BaseModel):
    initial_outlay: str | float | int
    cash_flows: list[str | float | int]
    discount_rate_pct: str | float | int


class ConcentrationRequest(BaseModel):
    exposures: list[dict[str, Any]]
    currency: str = "INR"


@router.get("/health")
async def cfo_health(current_user: Any = Depends(get_current_user)) -> dict[str, Any]:
    return {
        "status": "ok",
        "module": "mitra_cfo",
        "mode": "read_only_deterministic",
        "tenant_id": _tenant_id_of(current_user),
    }


@router.post("/snapshots/upload-xlsx", status_code=status.HTTP_201_CREATED)
async def upload_xlsx_snapshot(
    request: Request,
    x_filename: str | None = Header(default=None, alias="X-Filename"),
    x_app_key: str | None = Header(default="mitracfo", alias="X-App-Key"),
    current_user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty request body.")
    safe_name = _sanitize_filename(x_filename)
    try:
        validate_xlsx_bytes(raw_bytes, safe_name)
        parsed = await run_in_threadpool(parse_workbook_isolated, raw_bytes)
    except WorkbookSecurityError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Workbook could not be parsed safely: {type(exc).__name__}",
        ) from exc

    if getattr(parsed, "errors", None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Workbook validation failed.", "errors": parsed.errors},
        )

    snapshot_v1 = build_snapshot_v1(parsed.summary, parsed.items, source_type="manual_xlsx")
    return await service.persist_snapshot_v1(
        session,
        tenant_id=_tenant_id_of(current_user),
        app_key=str(x_app_key or "mitracfo").strip().lower(),
        user_id=_user_id_of(current_user),
        snapshot=snapshot_v1,
        file_name=safe_name,
        raw_bytes=raw_bytes,
        issues=getattr(parsed, "warnings", None),
    )


@router.post("/snapshots/sync-erp", status_code=status.HTTP_201_CREATED)
async def sync_erp_snapshot(
    body: ErpSyncRequest,
    x_app_key: str | None = Header(default="mitracfo", alias="X-App-Key"),
    current_user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    tenant_id = _tenant_id_of(current_user)
    app_key = str(x_app_key or "mitracfo").strip().lower()
    snapshot_v1 = await erp_sync.build_snapshot_from_erp(
        session,
        tenant_id=tenant_id,
        app_key=app_key,
        company_name=body.company_name,
        accounting_entity_id=body.accounting_entity_id,
        as_of=body.as_of,
    )
    return await service.persist_snapshot_v1(
        session,
        tenant_id=tenant_id,
        app_key=app_key,
        user_id=_user_id_of(current_user),
        snapshot=snapshot_v1,
        file_name=f"erp_sync_{snapshot_v1.as_of_date.isoformat()}.json",
    )


@router.get("/snapshots")
async def list_cfo_snapshots(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    items = await service.list_snapshots(session, tenant_id=_tenant_id_of(current_user), limit=limit)
    return {"snapshots": items}


@router.get("/intelligence")
async def get_cfo_intelligence(
    upload_id: str | None = Query(default=None),
    current_user: Any = Depends(get_current_user),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await service.get_cfo_intelligence_for_tenant(
        session,
        tenant_id=_tenant_id_of(current_user),
        upload_id=upload_id,
    )


@router.post("/simulate")
async def simulate_cfo_runway(
    body: SimulateRunwayRequest,
    current_user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    _ = current_user
    return service.run_what_if_simulation(body.model_dump())


@router.post("/analytics/cvp")
async def analyze_cvp(
    body: CvpRequest,
    current_user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    _ = current_user
    return compute_cvp_analysis(
        selling_price_per_unit=Decimal(str(body.selling_price_per_unit)),
        variable_cost_per_unit=Decimal(str(body.variable_cost_per_unit)),
        fixed_costs=Decimal(str(body.fixed_costs)),
        units_sold=Decimal(str(body.current_units)) if body.current_units is not None else None,
    )


@router.post("/analytics/capex")
async def analyze_capex(
    body: CapexRequest,
    current_user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    _ = current_user
    return compute_capex_appraisal(
        initial_outlay=Decimal(str(body.initial_outlay)),
        cash_flows=[Decimal(str(x)) for x in body.cash_flows],
        discount_rate_pct=Decimal(str(body.discount_rate_pct)),
    )


@router.post("/analytics/concentration")
async def analyze_concentration(
    body: ConcentrationRequest,
    current_user: Any = Depends(get_current_user),
) -> dict[str, Any]:
    _ = current_user
    items = [
        ExposureItem(
            counterparty=str(row.get("counterparty") or row.get("name") or row.get("party") or ""),
            amount=Decimal(str(row.get("amount") or row.get("exposure") or "0")),
        )
        for row in body.exposures
    ]
    return compute_concentration_hhi(items, currency=body.currency)
