"""Async CFO-13 Executive Board Pack integrator."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.mitra_cfo import actions_service, compliance_service
from app.modules.mitra_cfo.engine.formatting import escape_markdown
from app.modules.mitra_cfo.service import get_cfo_intelligence_for_tenant


async def build_executive_board_pack(
    session: AsyncSession,
    *,
    tenant_id: str,
    upload_id: str | None = None,
) -> dict[str, Any]:
    """Assemble an executive Board Pack from snapshot intelligence, warnings, actions, and compliance."""
    bundle = await get_cfo_intelligence_for_tenant(
        session,
        tenant_id=tenant_id,
        upload_id=upload_id,
    )
    warnings = await actions_service.list_warnings(session, tenant_id=tenant_id)
    actions = await actions_service.list_actions(session, tenant_id=tenant_id)
    compliance = await compliance_service.list_obligations(session, tenant_id=tenant_id)

    intel = bundle["intelligence"]
    brief = bundle["business_brief"]
    company_name = intel.get("company_name") or "Company"
    as_of_date = intel.get("as_of_date") or ""

    open_warnings = [w for w in warnings if w.get("status") == "open"]
    open_actions = [a for a in actions if a.get("status") not in {"completed", "rejected", "superseded"}]
    unknown_due_actions = [a for a in open_actions if a.get("due_date") is None]

    lines = [
        f"# {escape_markdown(str(company_name))} — Executive Board Pack",
        f"**As-of Date:** {escape_markdown(str(as_of_date))} | **Readiness:** {escape_markdown(str(intel.get('readiness_status', 'unknown')))}",
        "",
        "## 1. Executive Business Brief",
        str(brief.get("markdown") or "Business Brief unavailable."),
        "",
        f"## 2. Early-Warning Signals ({len(open_warnings)} open)",
    ]
    for w in open_warnings[:10]:
        lines.append(
            f"- **[{escape_markdown(w['severity'].upper())}]** {escape_markdown(w['title'])}: {escape_markdown(w['explanation'])}"
        )
    if not open_warnings:
        lines.append("- No open early-warning signals persisted.")

    lines.extend(["", f"## 3. Management Actions ({len(open_actions)} active, {len(unknown_due_actions)} Due Date Unknown)"])
    for a in open_actions[:10]:
        lines.append(
            f"- **{escape_markdown(a['title'])}** ({escape_markdown(a['status'])}) — Due: {escape_markdown(a['due_date'] or 'Due Date Unknown')}"
        )
    if not open_actions:
        lines.append("- No active management actions.")

    comp_sum = compliance.get("summary") or {}
    lines.extend(
        [
            "",
            "## 4. Statutory Compliance Oversight",
            f"- Total obligations tracked: {comp_sum.get('total', 0)} | Confirmed overdue: {comp_sum.get('confirmed_overdue', 0)} | Due Date Unknown: {comp_sum.get('due_date_unknown', 0)}",
            "",
            "_Disclaimer: Read-only deterministic decision support. Qualified CA/CS/legal professionals retain filing and certification authority._",
        ]
    )

    return {
        "tenant_id": tenant_id,
        "upload_id": bundle["upload_id"],
        "company_name": company_name,
        "as_of_date": as_of_date,
        "intelligence": intel,
        "business_brief": brief,
        "warnings_summary": {"total": len(warnings), "open": len(open_warnings), "items": open_warnings[:10]},
        "actions_summary": {
            "total": len(actions),
            "active": len(open_actions),
            "due_date_unknown": len(unknown_due_actions),
            "items": open_actions[:10],
        },
        "compliance_summary": comp_sum,
        "markdown": "\n".join(lines),
    }
