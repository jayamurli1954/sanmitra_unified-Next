"""MitraCFO FastAPI router (`/api/v1/cfo/*`).

Read-only CFO intelligence, hardened `.xlsx` ingestion, ERP live-read sync,
persisted warnings/actions/compliance, Board Pack, pricing, and deterministic
analytics gated by `mitra_cfo` module entitlement.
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

from app.core.billing.pricing import get_mitracfo_pricing_for_tenant
from app.core.modules.dependencies import require_enabled_module
from app.core.permissions.rbac import Role, require_roles
from app.core.tenants.service import get_tenant
from app.db.postgres import get_async_session
from app.modules.mitra_cfo import (
    actions_service,
    board_pack_service,
    compliance_service,
    erp_sync,
    service,
)
from app.modules.mitra_cfo.engine.capex_corpfina import (
    compute_capex_appraisal,
    compute_corporate_finance_summary,
)
from app.modules.mitra_cfo.engine.cost_strategy import (
    compute_cvp_analysis,
    compute_make_or_buy,
)
from app.modules.mitra_cfo.engine.risk_growth import (
    ExposureItem,
    LossScenario,
    compute_concentration_hhi,
    compute_expected_loss,
    compute_growth_and_value,
)
from app.modules.mitra_cfo.engine.transform_partnering import compute_transformation_roi
from app.modules.mitra_cfo.ingestion.isolated_parser import parse_workbook_isolated
from app.modules.mitra_cfo.ingestion.schemas import build_snapshot_v1
from app.modules.mitra_cfo.ingestion.workbook_security import (
    MAX_UPLOAD_BYTES,
    WorkbookSecurityError,
    validate_xlsx_bytes,
)

router = APIRouter(
    prefix="/cfo",
    tags=["mitra-cfo"],
    dependencies=[Depends(require_enabled_module("mitra_cfo"))],
)

# Who may use MitraCFO. Reading intelligence, reports and warnings is open to the
# finance-facing roles; anything that stores data or changes status needs a write
# role. HR/payroll roles and plain operators are deliberately excluded because
# CFO snapshots contain cash, income and customer/vendor balances.
CFO_READ_ROLES = (
    Role.super_admin,
    Role.tenant_admin,
    Role.accountant,
    Role.ca_viewer,
    Role.viewer,
)
CFO_WRITE_ROLES = (
    Role.super_admin,
    Role.tenant_admin,
    Role.accountant,
)
_cfo_reader = require_roles(CFO_READ_ROLES)
_cfo_writer = require_roles(CFO_WRITE_ROLES)

_UPLOAD_TOO_LARGE = "Uploaded workbook exceeds the 5 MiB limit."


async def _read_bounded_body(request: Request) -> bytes:
    """Read the upload body without ever buffering more than MAX_UPLOAD_BYTES.

    The Content-Length header is checked first so an honest oversized upload is
    refused before any bytes are read; the body is then streamed and counted so a
    missing or false Content-Length cannot bypass the limit.
    """
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=_UPLOAD_TOO_LARGE,
                )
        except ValueError:
            pass  # malformed header: the streaming count below still enforces the limit

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=_UPLOAD_TOO_LARGE,
            )
        chunks.append(chunk)
    return b"".join(chunks)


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


def _opt_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    return Decimal(str(val))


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


class MakeOrBuyRequest(BaseModel):
    volume_units: str | float | int
    make_fixed_cost: str | float | int
    make_variable_cost_per_unit: str | float | int
    buy_unit_price: str | float | int
    make_opportunity_cost: str | float | int = "0"
    buy_fixed_setup_cost: str | float | int = "0"
    avoidable_fixed_cost: str | float | int = "0"
    currency: str = "INR"


class CapexRequest(BaseModel):
    initial_outlay: str | float | int
    cash_flows: list[str | float | int]
    discount_rate_pct: str | float | int


class CorpFinRequest(BaseModel):
    cash_available_for_debt_service: str | float | int | None = None
    principal_due: str | float | int | None = None
    interest_due: str | float | int | None = None
    equity_value: str | float | int | None = None
    debt_value: str | float | int | None = None
    cost_of_equity_pct: str | float | int | None = None
    pre_tax_cost_of_debt_pct: str | float | int | None = None
    effective_tax_rate_pct: str | float | int | None = None
    committed_facility_limit: str | float | int | None = None
    currency: str = "INR"


class TransformRoiRequest(BaseModel):
    baseline_close_days: str | float | int | None = None
    target_close_days: str | float | int | None = None
    manual_hours_per_month: str | float | int | None = None
    automation_hours_saved_per_month: str | float | int | None = None
    hourly_rate: str | float | int | None = None
    implementation_cost: str | float | int | None = None
    recurring_monthly_cost: str | float | int | None = None
    currency: str = "INR"


class ConcentrationRequest(BaseModel):
    exposures: list[dict[str, Any]]
    currency: str = "INR"


class ExpectedLossRequest(BaseModel):
    scenarios: list[dict[str, Any]]
    currency: str = "INR"


class GrowthValueRequest(BaseModel):
    prior_revenue: str | float | int | None = None
    current_revenue: str | float | int | None = None
    ebitda: str | float | int | None = None
    nopat: str | float | int | None = None
    invested_capital: str | float | int | None = None
    wacc_pct: str | float | int | None = None
    ev_ebitda_multiple: str | float | int | None = None
    net_debt: str | float | int | None = None
    currency: str = "INR"


class CreateActionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    owner_role: str = Field(default="analyst", max_length=64)
    due_date: date | None = None
    expected_impact_amount: str | float | int | None = None
    currency: str = Field(default="INR", min_length=3, max_length=8)
    upload_id: str | None = None
    warning_id: str | None = None


class UpdateActionStatusRequest(BaseModel):
    status: str
    note: str | None = None


class CreateObligationRequest(BaseModel):
    category: str
    title: str = Field(min_length=1, max_length=240)
    authority_or_form: str | None = None
    period_label: str | None = None
    applicability_status: str = "pending_qualification"
    due_date: date | None = None
    estimated_exposure_amount: str | float | int | None = None
    currency: str = Field(default="INR", min_length=3, max_length=8)
    qualified_reviewer_note: str | None = None
    evidence_reference: str | None = None


class UpdateObligationStatusRequest(BaseModel):
    status: str
    qualified_reviewer_note: str | None = None


@router.get("/health")
async def cfo_health(current_user: Any = Depends(_cfo_reader)) -> dict[str, Any]:
    return {
        "status": "ok",
        "module": "mitra_cfo",
        "mode": "read_only_deterministic",
        "tenant_id": _tenant_id_of(current_user),
    }


@router.get("/pricing")
async def cfo_pricing(current_user: Any = Depends(_cfo_reader)) -> dict[str, Any]:
    tenant_id = _tenant_id_of(current_user)
    active_paid: list[str] = []
    if tenant_id:
        tenant = await get_tenant(tenant_id)
        if isinstance(tenant, dict):
            subs = tenant.get("active_paid_app_keys") or tenant.get("paid_apps") or []
            if isinstance(subs, (list, tuple, set)):
                active_paid.extend(str(s) for s in subs)
            if tenant.get("subscription_status") == "active" and tenant.get("app_key"):
                active_paid.append(str(tenant["app_key"]))
    return get_mitracfo_pricing_for_tenant(active_paid)


@router.post("/snapshots/upload-xlsx", status_code=status.HTTP_201_CREATED)
async def upload_xlsx_snapshot(
    request: Request,
    x_filename: str | None = Header(default=None, alias="X-Filename"),
    x_app_key: str | None = Header(default="mitracfo", alias="X-App-Key"),
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    raw_bytes = await _read_bounded_body(request)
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
    current_user: Any = Depends(_cfo_writer),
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
        issues=erp_sync.snapshot_quality_issues(snapshot_v1),
    )


@router.get("/snapshots")
async def list_cfo_snapshots(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    items = await service.list_snapshots(session, tenant_id=_tenant_id_of(current_user), limit=limit)
    return {"snapshots": items}


@router.get("/intelligence")
async def get_cfo_intelligence(
    upload_id: str | None = Query(default=None),
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await service.get_cfo_intelligence_for_tenant(
        session,
        tenant_id=_tenant_id_of(current_user),
        upload_id=upload_id,
    )


@router.get("/board-pack")
async def get_cfo_board_pack(
    upload_id: str | None = Query(default=None),
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await board_pack_service.build_executive_board_pack(
        session,
        tenant_id=_tenant_id_of(current_user),
        upload_id=upload_id,
    )


@router.post("/warnings/sync")
async def sync_cfo_warnings(
    upload_id: str | None = Query(default=None),
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await actions_service.sync_warnings_for_tenant(
        session,
        tenant_id=_tenant_id_of(current_user),
        upload_id=upload_id,
    )


@router.get("/warnings")
async def list_cfo_warnings(
    status_filter: str | None = Query(default=None, alias="status"),
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    items = await actions_service.list_warnings(
        session,
        tenant_id=_tenant_id_of(current_user),
        status_filter=status_filter,
    )
    return {"warnings": items}


@router.post("/actions", status_code=status.HTTP_201_CREATED)
async def create_cfo_action(
    body: CreateActionRequest,
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await actions_service.create_action(
        session,
        tenant_id=_tenant_id_of(current_user),
        user_id=_user_id_of(current_user),
        title=body.title,
        owner_role=body.owner_role,
        due_date=body.due_date,
        expected_impact_amount=body.expected_impact_amount,
        currency=body.currency,
        upload_id=body.upload_id,
        warning_id=body.warning_id,
    )


@router.get("/actions")
async def list_cfo_actions(
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    items = await actions_service.list_actions(session, tenant_id=_tenant_id_of(current_user))
    return {"actions": items}


@router.patch("/actions/{action_id}/status")
async def update_cfo_action_status(
    action_id: str,
    body: UpdateActionStatusRequest,
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await actions_service.update_action_status(
        session,
        tenant_id=_tenant_id_of(current_user),
        action_id=action_id,
        new_status=body.status,
        user_id=_user_id_of(current_user),
        note=body.note,
    )


@router.post("/compliance", status_code=status.HTTP_201_CREATED)
async def create_cfo_obligation(
    body: CreateObligationRequest,
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await compliance_service.create_obligation(
        session,
        tenant_id=_tenant_id_of(current_user),
        user_id=_user_id_of(current_user),
        category=body.category,
        title=body.title,
        authority_or_form=body.authority_or_form,
        period_label=body.period_label,
        applicability_status=body.applicability_status,
        due_date=body.due_date,
        estimated_exposure_amount=body.estimated_exposure_amount,
        currency=body.currency,
        qualified_reviewer_note=body.qualified_reviewer_note,
        evidence_reference=body.evidence_reference,
    )


@router.get("/compliance")
async def list_cfo_obligations(
    current_user: Any = Depends(_cfo_reader),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await compliance_service.list_obligations(session, tenant_id=_tenant_id_of(current_user))


@router.patch("/compliance/{obligation_id}/status")
async def update_cfo_obligation_status(
    obligation_id: str,
    body: UpdateObligationStatusRequest,
    current_user: Any = Depends(_cfo_writer),
    session: AsyncSession = Depends(get_async_session),
) -> dict[str, Any]:
    return await compliance_service.update_obligation_status(
        session,
        tenant_id=_tenant_id_of(current_user),
        obligation_id=obligation_id,
        new_status=body.status,
        qualified_reviewer_note=body.qualified_reviewer_note,
    )


@router.post("/simulate")
async def simulate_cfo_runway(
    body: SimulateRunwayRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return service.run_what_if_simulation(body.model_dump())


@router.post("/analytics/cvp")
async def analyze_cvp(
    body: CvpRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_cvp_analysis(
        selling_price_per_unit=Decimal(str(body.selling_price_per_unit)),
        variable_cost_per_unit=Decimal(str(body.variable_cost_per_unit)),
        fixed_costs=Decimal(str(body.fixed_costs)),
        units_sold=Decimal(str(body.current_units)) if body.current_units is not None else None,
    )


@router.post("/analytics/make-or-buy")
async def analyze_make_or_buy(
    body: MakeOrBuyRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_make_or_buy(
        volume_units=Decimal(str(body.volume_units)),
        make_fixed_cost=Decimal(str(body.make_fixed_cost)),
        make_variable_cost_per_unit=Decimal(str(body.make_variable_cost_per_unit)),
        buy_unit_price=Decimal(str(body.buy_unit_price)),
        make_opportunity_cost=Decimal(str(body.make_opportunity_cost)),
        buy_fixed_setup_cost=Decimal(str(body.buy_fixed_setup_cost)),
        avoidable_fixed_cost=Decimal(str(body.avoidable_fixed_cost)),
        currency=body.currency,
    )


@router.post("/analytics/capex")
async def analyze_capex(
    body: CapexRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_capex_appraisal(
        initial_outlay=Decimal(str(body.initial_outlay)),
        cash_flows=[Decimal(str(x)) for x in body.cash_flows],
        discount_rate_pct=Decimal(str(body.discount_rate_pct)),
    )


@router.post("/analytics/corporate-finance")
async def analyze_corporate_finance(
    body: CorpFinRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_corporate_finance_summary(
        cash_available_for_debt_service=_opt_dec(body.cash_available_for_debt_service),
        principal_due=_opt_dec(body.principal_due),
        interest_due=_opt_dec(body.interest_due),
        equity_value=_opt_dec(body.equity_value),
        debt_value=_opt_dec(body.debt_value),
        cost_of_equity_pct=_opt_dec(body.cost_of_equity_pct),
        pre_tax_cost_of_debt_pct=_opt_dec(body.pre_tax_cost_of_debt_pct),
        effective_tax_rate_pct=_opt_dec(body.effective_tax_rate_pct),
        committed_facility_limit=_opt_dec(body.committed_facility_limit),
        currency=body.currency,
    )


@router.post("/analytics/transform-roi")
async def analyze_transform_roi(
    body: TransformRoiRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_transformation_roi(
        baseline_close_days=_opt_dec(body.baseline_close_days),
        target_close_days=_opt_dec(body.target_close_days),
        manual_hours_per_month=_opt_dec(body.manual_hours_per_month),
        automation_hours_saved_per_month=_opt_dec(body.automation_hours_saved_per_month),
        hourly_rate=_opt_dec(body.hourly_rate),
        implementation_cost=_opt_dec(body.implementation_cost),
        recurring_monthly_cost=_opt_dec(body.recurring_monthly_cost),
        currency=body.currency,
    )


@router.post("/analytics/concentration")
async def analyze_concentration(
    body: ConcentrationRequest,
    current_user: Any = Depends(_cfo_reader),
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


@router.post("/analytics/expected-loss")
async def analyze_expected_loss(
    body: ExpectedLossRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    scenarios = [
        LossScenario(
            scenario=str(row.get("scenario") or row.get("name") or ""),
            probability=Decimal(str(row.get("probability") or "0")),
            loss_amount=Decimal(str(row.get("loss_amount") or row.get("amount") or "0")),
        )
        for row in body.scenarios
    ]
    return compute_expected_loss(scenarios, currency=body.currency)


@router.post("/analytics/growth-value")
async def analyze_growth_value(
    body: GrowthValueRequest,
    current_user: Any = Depends(_cfo_reader),
) -> dict[str, Any]:
    _ = current_user
    return compute_growth_and_value(
        prior_revenue=_opt_dec(body.prior_revenue),
        current_revenue=_opt_dec(body.current_revenue),
        ebitda=_opt_dec(body.ebitda),
        nopat=_opt_dec(body.nopat),
        invested_capital=_opt_dec(body.invested_capital),
        wacc_pct=_opt_dec(body.wacc_pct),
        ev_ebitda_multiple=_opt_dec(body.ev_ebitda_multiple),
        net_debt=_opt_dec(body.net_debt),
        currency=body.currency,
    )
