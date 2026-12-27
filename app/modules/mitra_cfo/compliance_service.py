"""Async CFO-12 Statutory Compliance Oversight service.

Never invents statutory deadlines, tax rates, or applicability conclusions.
Missing due dates remain None ('Due Date Unknown') and are excluded from
confirmed overdue counts.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.mitra_cfo.actions_service import parse_finite_money
from app.modules.mitra_cfo.service import set_tenant_rls_context

VALID_CATEGORIES = frozenset(
    {
        "gst",
        "tds_tcs",
        "income_tax",
        "payroll_labour",
        "corporate_mca",
        "msme",
        "fema",
        "customs",
        "other",
    }
)
VALID_APPLICABILITY = frozenset({"applicable", "not_applicable", "pending_qualification"})
VALID_COMPLIANCE_STATUSES = frozenset(
    {"open", "in_preparation", "pending_ca_review", "filed_verified", "waived_documented", "not_applicable"}
)


async def create_obligation(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str | None,
    category: str,
    title: str,
    authority_or_form: str | None = None,
    period_label: str | None = None,
    applicability_status: str = "pending_qualification",
    due_date: date | None = None,
    estimated_exposure_amount: Any = None,
    currency: str = "INR",
    qualified_reviewer_note: str | None = None,
    evidence_reference: str | None = None,
) -> dict[str, Any]:
    if category not in VALID_CATEGORIES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid compliance category.")
    if applicability_status not in VALID_APPLICABILITY:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid applicability status.")

    exp_dec = parse_finite_money(estimated_exposure_amount, field_name="estimated_exposure_amount")
    await set_tenant_rls_context(session, tenant_id)
    obl_id = str(uuid4())
    obl_key = f"{category}:{obl_id}"

    await session.execute(
        text(
            """
            INSERT INTO virtual_cfo.cfo_compliance_obligations (
                id, tenant_id, obligation_key, category, title, authority_or_form,
                period_label, applicability_status, due_date, status,
                estimated_exposure_amount, currency, qualified_reviewer_note,
                evidence_reference, created_by_user_id
            ) VALUES (
                :id, :tenant_id, :obligation_key, :category, :title, :authority_or_form,
                :period_label, :applicability_status, :due_date, 'open',
                :estimated_exposure_amount, :currency, :qualified_reviewer_note,
                :evidence_reference, :created_by_user_id
            )
            """
        ),
        {
            "id": obl_id,
            "tenant_id": tenant_id,
            "obligation_key": obl_key,
            "category": category,
            "title": title[:240],
            "authority_or_form": authority_or_form[:120] if authority_or_form else None,
            "period_label": period_label[:64] if period_label else None,
            "applicability_status": applicability_status,
            "due_date": due_date,
            "estimated_exposure_amount": exp_dec,
            "currency": currency[:8],
            "qualified_reviewer_note": qualified_reviewer_note,
            "evidence_reference": evidence_reference,
            "created_by_user_id": user_id,
        },
    )
    await session.commit()
    return {
        "id": obl_id,
        "category": category,
        "title": title[:240],
        "applicability_status": applicability_status,
        "due_date": due_date.isoformat() if due_date else None,
        "due_date_status": "known" if due_date else "Due Date Unknown",
        "status": "open",
        "estimated_exposure_amount": str(exp_dec) if exp_dec is not None else None,
        "currency": currency[:8],
    }


async def list_obligations(session: AsyncSession, *, tenant_id: str) -> dict[str, Any]:
    await set_tenant_rls_context(session, tenant_id)
    res = await session.execute(
        text(
            """
            SELECT id, obligation_key, category, title, authority_or_form, period_label,
                   applicability_status, due_date, status, estimated_exposure_amount,
                   currency, qualified_reviewer_note, evidence_reference, created_at
            FROM virtual_cfo.cfo_compliance_obligations
            WHERE tenant_id = :tenant_id
            ORDER BY due_date ASC NULLS LAST, created_at DESC
            """
        ),
        {"tenant_id": tenant_id},
    )
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    items: list[dict[str, Any]] = []
    confirmed_overdue = 0
    unknown_due_count = 0

    for r in res.mappings().all():
        due_dt = r["due_date"]
        is_closed = r["status"] in {"filed_verified", "waived_documented", "not_applicable"}
        if due_dt is None:
            unknown_due_count += 1
        elif not is_closed and due_dt < today:
            confirmed_overdue += 1
        items.append(
            {
                "id": str(r["id"]),
                "obligation_key": r["obligation_key"],
                "category": r["category"],
                "title": r["title"],
                "authority_or_form": r["authority_or_form"],
                "period_label": r["period_label"],
                "applicability_status": r["applicability_status"],
                "due_date": due_dt.isoformat() if due_dt else None,
                "due_date_status": "known" if due_dt else "Due Date Unknown",
                "status": r["status"],
                "estimated_exposure_amount": str(r["estimated_exposure_amount"]) if r["estimated_exposure_amount"] is not None else None,
                "currency": r["currency"],
                "qualified_reviewer_note": r["qualified_reviewer_note"],
                "evidence_reference": r["evidence_reference"],
            }
        )

    return {
        "obligations": items,
        "summary": {
            "total": len(items),
            "confirmed_overdue": confirmed_overdue,
            "due_date_unknown": unknown_due_count,
        },
        "disclosure": (
            "MitraCFO tracks compliance records for management visibility only. "
            "Qualified CA, CS, or legal professionals retain filing and certification authority."
        ),
    }


async def update_obligation_status(
    session: AsyncSession,
    *,
    tenant_id: str,
    obligation_id: str,
    new_status: str,
    qualified_reviewer_note: str | None = None,
) -> dict[str, Any]:
    if new_status not in VALID_COMPLIANCE_STATUSES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid compliance status.")
    await set_tenant_rls_context(session, tenant_id)
    res = await session.execute(
        text(
            """
            UPDATE virtual_cfo.cfo_compliance_obligations
            SET status = :new_status,
                qualified_reviewer_note = COALESCE(:note, qualified_reviewer_note),
                updated_at = NOW()
            WHERE tenant_id = :tenant_id AND id = :obligation_id
            RETURNING id, status
            """
        ),
        {
            "tenant_id": tenant_id,
            "obligation_id": obligation_id,
            "new_status": new_status,
            "note": qualified_reviewer_note,
        },
    )
    row = res.mappings().first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Compliance obligation not found.")
    await session.commit()
    return {"id": str(row["id"]), "status": row["status"]}
