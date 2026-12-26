"""Async CFO-17 (Early-Warning Signals) & CFO-18 (Management Actions) service."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.mitra_cfo.service import (
    get_cfo_intelligence_for_tenant,
    set_tenant_rls_context,
)

VALID_ACTION_STATUSES = frozenset(
    {"proposed", "approved", "in_progress", "completed", "rejected", "superseded"}
)
VALID_WARNING_STATUSES = frozenset({"open", "acknowledged", "resolved", "dismissed"})


def parse_finite_money(raw: Any, *, field_name: str = "amount") -> Decimal | None:
    if raw is None or raw == "":
        return None
    try:
        val = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid decimal for {field_name}.",
        ) from exc
    if not val.is_finite():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{field_name} must be finite.",
        )
    return val


async def sync_warnings_for_tenant(
    session: AsyncSession,
    *,
    tenant_id: str,
    upload_id: str | None = None,
) -> dict[str, Any]:
    """Derive deterministic CFO-17 warning signals from the latest snapshot and persist them."""
    bundle = await get_cfo_intelligence_for_tenant(
        session,
        tenant_id=tenant_id,
        upload_id=upload_id,
    )
    resolved_upload_id = bundle["upload_id"]
    intel = bundle["intelligence"]
    risk_signals = intel.get("risk_signals") or []

    await set_tenant_rls_context(session, tenant_id)
    synced = 0
    for sig in risk_signals:
        code = str(sig.get("code") or sig.get("signal_key") or f"SIGNAL_{synced + 1}")[:120]
        severity = str(sig.get("severity") or "medium").lower()
        if severity not in {"critical", "high", "medium", "low"}:
            severity = "medium"
        title = str(sig.get("title") or code)[:240]
        explanation = str(sig.get("explanation") or sig.get("message") or title)
        observed = str(sig.get("observed_value")) if sig.get("observed_value") is not None else None
        threshold = str(sig.get("threshold_value")) if sig.get("threshold_value") is not None else None
        category = str(sig.get("category") or "liquidity")[:48]

        await session.execute(
            text(
                """
                INSERT INTO virtual_cfo.cfo_warning_signals (
                    id, tenant_id, upload_id, signal_key, category, severity,
                    title, explanation, observed_value, threshold_value, status
                ) VALUES (
                    :id, :tenant_id, :upload_id, :signal_key, :category, :severity,
                    :title, :explanation, :observed_value, :threshold_value, 'open'
                )
                ON CONFLICT (tenant_id, upload_id, signal_key) DO UPDATE SET
                    severity = EXCLUDED.severity,
                    title = EXCLUDED.title,
                    explanation = EXCLUDED.explanation,
                    observed_value = EXCLUDED.observed_value,
                    threshold_value = EXCLUDED.threshold_value,
                    updated_at = NOW()
                """
            ),
            {
                "id": str(uuid4()),
                "tenant_id": tenant_id,
                "upload_id": resolved_upload_id,
                "signal_key": code,
                "category": category,
                "severity": severity,
                "title": title,
                "explanation": explanation,
                "observed_value": observed,
                "threshold_value": threshold,
            },
        )
        synced += 1

    await session.commit()
    return {"upload_id": resolved_upload_id, "synced_count": synced}


async def list_warnings(
    session: AsyncSession,
    *,
    tenant_id: str,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    await set_tenant_rls_context(session, tenant_id)
    if status_filter and status_filter not in VALID_WARNING_STATUSES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid warning status.")

    if status_filter:
        res = await session.execute(
            text(
                """
                SELECT id, upload_id, signal_key, category, severity, title, explanation,
                       observed_value, threshold_value, status, created_at, updated_at
                FROM virtual_cfo.cfo_warning_signals
                WHERE tenant_id = :tenant_id AND status = :status_filter
                ORDER BY created_at DESC
                """
            ),
            {"tenant_id": tenant_id, "status_filter": status_filter},
        )
    else:
        res = await session.execute(
            text(
                """
                SELECT id, upload_id, signal_key, category, severity, title, explanation,
                       observed_value, threshold_value, status, created_at, updated_at
                FROM virtual_cfo.cfo_warning_signals
                WHERE tenant_id = :tenant_id
                ORDER BY created_at DESC
                """
            ),
            {"tenant_id": tenant_id},
        )
    return [
        {
            "id": str(r["id"]),
            "upload_id": str(r["upload_id"]),
            "signal_key": r["signal_key"],
            "category": r["category"],
            "severity": r["severity"],
            "title": r["title"],
            "explanation": r["explanation"],
            "observed_value": r["observed_value"],
            "threshold_value": r["threshold_value"],
            "status": r["status"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in res.mappings().all()
    ]


async def create_action(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str | None,
    title: str,
    owner_role: str = "analyst",
    due_date: date | None = None,
    expected_impact_amount: Any = None,
    currency: str = "INR",
    upload_id: str | None = None,
    warning_id: str | None = None,
) -> dict[str, Any]:
    await set_tenant_rls_context(session, tenant_id)
    impact = parse_finite_money(expected_impact_amount, field_name="expected_impact_amount")
    action_id = str(uuid4())
    action_key = f"act:{action_id}"

    await session.execute(
        text(
            """
            INSERT INTO virtual_cfo.cfo_management_actions (
                id, tenant_id, upload_id, warning_id, action_key, title,
                owner_role, due_date, status, expected_impact_amount, currency,
                created_by_user_id
            ) VALUES (
                :id, :tenant_id, :upload_id, :warning_id, :action_key, :title,
                :owner_role, :due_date, 'proposed', :expected_impact_amount, :currency,
                :created_by_user_id
            )
            """
        ),
        {
            "id": action_id,
            "tenant_id": tenant_id,
            "upload_id": upload_id,
            "warning_id": warning_id,
            "action_key": action_key,
            "title": title[:240],
            "owner_role": owner_role[:64],
            "due_date": due_date,
            "expected_impact_amount": impact,
            "currency": currency[:8],
            "created_by_user_id": user_id,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO virtual_cfo.cfo_action_history (
                tenant_id, action_id, previous_status, new_status, note, changed_by_user_id
            ) VALUES (
                :tenant_id, :action_id, NULL, 'proposed', 'Action created', :changed_by_user_id
            )
            """
        ),
        {"tenant_id": tenant_id, "action_id": action_id, "changed_by_user_id": user_id},
    )
    await session.commit()
    return {
        "id": action_id,
        "title": title[:240],
        "owner_role": owner_role[:64],
        "due_date": due_date.isoformat() if due_date else None,
        "status": "proposed",
        "expected_impact_amount": str(impact) if impact is not None else None,
        "currency": currency[:8],
    }


async def list_actions(session: AsyncSession, *, tenant_id: str) -> list[dict[str, Any]]:
    await set_tenant_rls_context(session, tenant_id)
    res = await session.execute(
        text(
            """
            SELECT id, upload_id, warning_id, action_key, title, owner_role,
                   due_date, status, expected_impact_amount, currency,
                   verification_note, created_at, updated_at
            FROM virtual_cfo.cfo_management_actions
            WHERE tenant_id = :tenant_id
            ORDER BY created_at DESC
            """
        ),
        {"tenant_id": tenant_id},
    )
    return [
        {
            "id": str(r["id"]),
            "upload_id": str(r["upload_id"]) if r["upload_id"] else None,
            "warning_id": str(r["warning_id"]) if r["warning_id"] else None,
            "action_key": r["action_key"],
            "title": r["title"],
            "owner_role": r["owner_role"],
            "due_date": r["due_date"].isoformat() if r["due_date"] else None,
            "due_date_status": "known" if r["due_date"] else "Due Date Unknown",
            "status": r["status"],
            "expected_impact_amount": str(r["expected_impact_amount"]) if r["expected_impact_amount"] is not None else None,
            "currency": r["currency"],
            "verification_note": r["verification_note"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else None,
        }
        for r in res.mappings().all()
    ]


async def update_action_status(
    session: AsyncSession,
    *,
    tenant_id: str,
    action_id: str,
    new_status: str,
    user_id: str | None,
    note: str | None = None,
) -> dict[str, Any]:
    if new_status not in VALID_ACTION_STATUSES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid action status.")
    await set_tenant_rls_context(session, tenant_id)
    res = await session.execute(
        text(
            """
            SELECT id, status FROM virtual_cfo.cfo_management_actions
            WHERE tenant_id = :tenant_id AND id = :action_id
            """
        ),
        {"tenant_id": tenant_id, "action_id": action_id},
    )
    row = res.mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Management action not found.")

    prev = row["status"]
    await session.execute(
        text(
            """
            UPDATE virtual_cfo.cfo_management_actions
            SET status = :new_status,
                verification_note = COALESCE(:note, verification_note),
                updated_at = NOW()
            WHERE tenant_id = :tenant_id AND id = :action_id
            """
        ),
        {"tenant_id": tenant_id, "action_id": action_id, "new_status": new_status, "note": note},
    )
    await session.execute(
        text(
            """
            INSERT INTO virtual_cfo.cfo_action_history (
                tenant_id, action_id, previous_status, new_status, note, changed_by_user_id
            ) VALUES (
                :tenant_id, :action_id, :prev, :new_status, :note, :changed_by_user_id
            )
            """
        ),
        {
            "tenant_id": tenant_id,
            "action_id": action_id,
            "prev": prev,
            "new_status": new_status,
            "note": note,
            "changed_by_user_id": user_id,
        },
    )
    await session.commit()
    return {"id": action_id, "previous_status": prev, "status": new_status}
