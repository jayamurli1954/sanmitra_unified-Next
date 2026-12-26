"""Async persistence & intelligence service for MitraCFO (`virtual_cfo` schema).

All SQL statements are static and parameterized, and every transaction sets
`SET LOCAL app.current_tenant_id = :tenant_id` for PostgreSQL RLS enforcement.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.mitra_cfo.engine.brief import render_business_brief
from app.modules.mitra_cfo.engine.engine import (
    SnapshotItemInput,
    UploadSnapshotInput,
    compute_cfo_intelligence,
)
from app.modules.mitra_cfo.engine.planning_performance import simulate_runway
from app.modules.mitra_cfo.ingestion.schemas import SnapshotSchemaV1


async def set_tenant_rls_context(session: AsyncSession, tenant_id: str) -> None:
    """Bind tenant_id into transaction-local PostgreSQL GUC for virtual_cfo RLS policies."""
    clean_tenant = str(tenant_id or "").strip()
    if not clean_tenant:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing tenant context.")
    await session.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": clean_tenant},
    )


async def persist_snapshot_v1(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    user_id: str | None,
    snapshot: SnapshotSchemaV1,
    file_name: str,
    raw_bytes: bytes | None = None,
    issues: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Persist a validated SnapshotSchemaV1 and its open AR/AP items under tenant RLS."""
    await set_tenant_rls_context(session, tenant_id)
    upload_id = uuid4()
    payload_bytes = raw_bytes if raw_bytes is not None else snapshot.model_dump_json().encode("utf-8")
    file_sha256 = hashlib.sha256(payload_bytes).hexdigest()
    has_warnings = bool(issues and any(i.get("severity") == "warning" for i in issues))
    validation_status = "valid_with_warnings" if has_warnings else "valid"

    await session.execute(
        text(
            """
            INSERT INTO virtual_cfo.financial_uploads (
                id, tenant_id, app_key, company_id, company_name, source_type,
                file_name, file_sha256, as_of_date, financial_year_start, currency,
                cash_and_bank, income_fytd, expense_fytd, ar_control_total, ap_control_total,
                validation_status, snapshot_payload, created_by_user_id
            ) VALUES (
                :id, :tenant_id, :app_key, :company_id, :company_name, :source_type,
                :file_name, :file_sha256, :as_of_date, :financial_year_start, :currency,
                :cash_and_bank, :income_fytd, :expense_fytd, :ar_control_total, :ap_control_total,
                :validation_status, CAST(:snapshot_payload AS jsonb), :created_by_user_id
            )
            """
        ),
        {
            "id": str(upload_id),
            "tenant_id": tenant_id,
            "app_key": app_key,
            "company_id": snapshot.company_id,
            "company_name": snapshot.company_name,
            "source_type": snapshot.source_type,
            "file_name": file_name[:255],
            "file_sha256": file_sha256,
            "as_of_date": snapshot.as_of_date,
            "financial_year_start": snapshot.financial_year_start,
            "currency": snapshot.currency,
            "cash_and_bank": snapshot.cash_and_bank,
            "income_fytd": snapshot.income_fytd,
            "expense_fytd": snapshot.expense_fytd,
            "ar_control_total": snapshot.ar_control_total,
            "ap_control_total": snapshot.ap_control_total,
            "validation_status": validation_status,
            "snapshot_payload": snapshot.model_dump_json(),
            "created_by_user_id": user_id,
        },
    )

    for item in snapshot.ar_aging:
        await session.execute(
            text(
                """
                INSERT INTO virtual_cfo.financial_snapshot_items (
                    tenant_id, upload_id, side, party, bill_no, bill_date, due_date,
                    due_date_status, pending_amount, original_amount, paid_amount,
                    is_msme, source_sheet, source_row
                ) VALUES (
                    :tenant_id, :upload_id, 'receivables', :party, :bill_no, :bill_date, :due_date,
                    :due_date_status, :pending_amount, :original_amount, :paid_amount,
                    false, :source_sheet, :source_row
                )
                """
            ),
            {
                "tenant_id": tenant_id,
                "upload_id": str(upload_id),
                "party": item.party,
                "bill_no": item.bill_no,
                "bill_date": item.bill_date,
                "due_date": item.due_date,
                "due_date_status": item.due_date_status,
                "pending_amount": item.pending_amount,
                "original_amount": item.original_amount,
                "paid_amount": item.paid_amount,
                "source_sheet": item.source_sheet,
                "source_row": item.source_row,
            },
        )

    for item in snapshot.ap_aging:
        await session.execute(
            text(
                """
                INSERT INTO virtual_cfo.financial_snapshot_items (
                    tenant_id, upload_id, side, party, bill_no, bill_date, due_date,
                    due_date_status, pending_amount, is_msme
                ) VALUES (
                    :tenant_id, :upload_id, 'payables', :party, :bill_no, :bill_date, :due_date,
                    :due_date_status, :pending_amount, :is_msme
                )
                """
            ),
            {
                "tenant_id": tenant_id,
                "upload_id": str(upload_id),
                "party": item.party,
                "bill_no": item.bill_no,
                "bill_date": item.bill_date,
                "due_date": item.due_date,
                "due_date_status": "known" if item.due_date else "unknown",
                "pending_amount": item.pending_amount,
                "is_msme": item.is_msme,
            },
        )

    for issue in issues or []:
        await session.execute(
            text(
                """
                INSERT INTO virtual_cfo.financial_validation_issues (
                    tenant_id, upload_id, severity, code, sheet_name, row_number, field_name, message
                ) VALUES (
                    :tenant_id, :upload_id, :severity, :code, :sheet_name, :row_number, :field_name, :message
                )
                """
            ),
            {
                "tenant_id": tenant_id,
                "upload_id": str(upload_id),
                "severity": str(issue.get("severity") or "warning"),
                "code": str(issue.get("code") or "VALIDATION_NOTE")[:64],
                "sheet_name": issue.get("sheet_name"),
                "row_number": issue.get("row_number"),
                "field_name": issue.get("field_name"),
                "message": str(issue.get("message") or ""),
            },
        )

    await session.commit()
    return {
        "upload_id": str(upload_id),
        "company_name": snapshot.company_name,
        "source_type": snapshot.source_type,
        "as_of_date": snapshot.as_of_date.isoformat(),
        "validation_status": validation_status,
        "ar_count": len(snapshot.ar_aging),
        "ap_count": len(snapshot.ap_aging),
    }


async def list_snapshots(session: AsyncSession, *, tenant_id: str, limit: int = 20) -> list[dict[str, Any]]:
    await set_tenant_rls_context(session, tenant_id)
    res = await session.execute(
        text(
            """
            SELECT id, company_id, company_name, source_type, file_name, as_of_date,
                   financial_year_start, currency, cash_and_bank, income_fytd, expense_fytd,
                   validation_status, created_at
            FROM virtual_cfo.financial_uploads
            WHERE tenant_id = :tenant_id
            ORDER BY created_at DESC
            LIMIT :limit
            """
        ),
        {"tenant_id": tenant_id, "limit": max(1, min(limit, 100))},
    )
    rows = res.mappings().all()
    return [
        {
            "upload_id": str(r["id"]),
            "company_id": r["company_id"],
            "company_name": r["company_name"],
            "source_type": r["source_type"],
            "file_name": r["file_name"],
            "as_of_date": r["as_of_date"].isoformat(),
            "financial_year_start": r["financial_year_start"].isoformat(),
            "currency": r["currency"],
            "cash_and_bank": str(r["cash_and_bank"]) if r["cash_and_bank"] is not None else None,
            "income_fytd": str(r["income_fytd"]) if r["income_fytd"] is not None else None,
            "expense_fytd": str(r["expense_fytd"]) if r["expense_fytd"] is not None else None,
            "validation_status": r["validation_status"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
        }
        for r in rows
    ]


async def get_cfo_intelligence_for_tenant(
    session: AsyncSession,
    *,
    tenant_id: str,
    upload_id: str | None = None,
) -> dict[str, Any]:
    await set_tenant_rls_context(session, tenant_id)
    if upload_id:
        res = await session.execute(
            text(
                """
                SELECT id, company_name, as_of_date, financial_year_start, currency,
                       cash_and_bank, income_fytd, expense_fytd, validation_status,
                       file_name, file_sha256, created_at
                FROM virtual_cfo.financial_uploads
                WHERE tenant_id = :tenant_id AND id = :upload_id
                """
            ),
            {"tenant_id": tenant_id, "upload_id": upload_id},
        )
    else:
        res = await session.execute(
            text(
                """
                SELECT id, company_name, as_of_date, financial_year_start, currency,
                       cash_and_bank, income_fytd, expense_fytd, validation_status,
                       file_name, file_sha256, created_at
                FROM virtual_cfo.financial_uploads
                WHERE tenant_id = :tenant_id
                ORDER BY created_at DESC
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id},
        )
    upload_row = res.mappings().first()
    if upload_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No financial snapshot found for this tenant. Upload an .xlsx workbook or sync from ERP first.",
        )

    items_res = await session.execute(
        text(
            """
            SELECT side, party, bill_no, bill_date, due_date, pending_amount
            FROM virtual_cfo.financial_snapshot_items
            WHERE tenant_id = :tenant_id AND upload_id = :upload_id
            ORDER BY id ASC
            """
        ),
        {"tenant_id": tenant_id, "upload_id": str(upload_row["id"])},
    )
    item_rows = items_res.mappings().all()

    upload_input = UploadSnapshotInput(
        upload_id=UUID(str(upload_row["id"])),
        workspace_id=UUID("00000000-0000-0000-0000-000000000000"),
        company_name=upload_row["company_name"],
        as_of_date=upload_row["as_of_date"],
        financial_year_start=upload_row["financial_year_start"],
        currency=upload_row["currency"],
        cash_and_bank=upload_row["cash_and_bank"],
        income_fytd=upload_row["income_fytd"],
        expense_fytd=upload_row["expense_fytd"],
        validation_status=upload_row["validation_status"],
        file_name=upload_row["file_name"],
        file_sha256=upload_row["file_sha256"],
        created_at=upload_row["created_at"] or datetime.now(timezone.utc),
        item_count=len(item_rows),
    )
    snapshot_items = [
        SnapshotItemInput(
            side=r["side"],
            party=r["party"],
            bill_no=r["bill_no"],
            bill_date=r["bill_date"],
            due_date=r["due_date"],
            pending_amount=Decimal(str(r["pending_amount"])),
        )
        for r in item_rows
    ]

    intel = compute_cfo_intelligence(upload_input, snapshot_items)
    brief = render_business_brief(intel)
    return {
        "tenant_id": tenant_id,
        "upload_id": str(upload_row["id"]),
        "intelligence": intel,
        "business_brief": brief,
    }


def run_what_if_simulation(payload: dict[str, Any]) -> dict[str, Any]:
    """Run stateless deterministic What-If runway simulation."""
    return simulate_runway(
        current_cash=Decimal(str(payload.get("current_cash", "0"))),
        monthly_revenue=Decimal(str(payload.get("monthly_revenue", "0"))),
        monthly_opex=Decimal(str(payload.get("monthly_opex", "0"))),
        overdue_ar=Decimal(str(payload.get("overdue_ar", "0"))),
        delta_monthly_opex=Decimal(str(payload.get("delta_monthly_opex", "0"))),
        ar_collection_pct=Decimal(str(payload.get("ar_collection_pct", "0"))),
        mom_revenue_growth_pct=Decimal(str(payload.get("mom_revenue_growth_pct", "0"))),
        horizon_months=int(payload.get("horizon_months", 12)),
        currency=str(payload.get("currency", "INR")),
        snapshot_id=payload.get("snapshot_id"),
    )
