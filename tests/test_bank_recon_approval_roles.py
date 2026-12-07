"""Bank statement vouchers: only voucher approvers may post immediately.

Regression for the Codex P1 on PR #13: the statement-voucher route accepted
`approve: true` from any business user and posted the journal entry, while the
normal voucher review route requires tenant_admin or super_admin.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from app.modules.business.routes import bank_recon_routes as routes
from app.modules.business.schemas import BankStatementVoucherRequest


def _call(monkeypatch, role: str, approve: bool) -> tuple[dict, dict]:
    seen: dict = {}

    async def fake_post(session, **kwargs):
        seen.update(kwargs)
        status = "posted" if kwargs["approve"] else "pending_approval"
        return {"statement_line_id": kwargs["statement_line_id"], "posting_status": status, "voucher": {}}

    monkeypatch.setattr(routes.bank_recon, "post_bank_statement_line_voucher", fake_post)
    monkeypatch.setattr(
        routes,
        "resolve_business_app_tenant",
        lambda **_: SimpleNamespace(tenant_id="t1", app_key="mitrabooks"),
    )
    payload = BankStatementVoucherRequest(
        statement_line_id="L1", account_id=1, offset_account_id=2, approve=approve,
    )
    result = asyncio.run(
        routes.business_bank_recon_statement_voucher(
            payload=payload,
            _module_context={},
            session=None,
            current_user={"sub": "u1", "role": role, "tenant_id": "t1"},
            x_tenant_id=None,
            x_app_key=None,
            x_idempotency_key=None,
        )
    )
    return seen, result


@pytest.mark.parametrize("role", ["accountant", "operator", "viewer", "ca_viewer", ""])
def test_non_approver_cannot_post_immediately(monkeypatch, role):
    seen, result = _call(monkeypatch, role, approve=True)
    assert seen["approve"] is False
    assert result["posting_status"] == "pending_approval"
    assert "waiting for approval" in result["note"]


@pytest.mark.parametrize("role", ["tenant_admin", "super_admin"])
def test_approver_can_post_immediately(monkeypatch, role):
    seen, result = _call(monkeypatch, role, approve=True)
    assert seen["approve"] is True
    assert "note" not in result


def test_approve_false_never_posts(monkeypatch):
    seen, result = _call(monkeypatch, "tenant_admin", approve=False)
    assert seen["approve"] is False
    assert "note" not in result
