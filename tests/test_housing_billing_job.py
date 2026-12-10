"""The background bill-generation job must actually run.

Regression: after the housing router was slimmed to a facade, the job looked up
``get_session_factory`` on the router module, failed with AttributeError and left
every "Generate Bills" request with no bills.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest

from app.modules.housing_compat import router as housing_router
from app.modules.housing_compat.helpers import shared as shared_helpers
from app.modules.housing_compat.routes import maintenance as maintenance_routes


class _Jobs:
    def __init__(self) -> None:
        self.doc: dict = {}

    async def update_one(self, _filter, update):
        self.doc.update(update.get("$set", {}))


@pytest.mark.parametrize("module", [maintenance_routes, shared_helpers])
def test_billing_job_completes(monkeypatch, module):
    jobs = _Jobs()
    calls: list[dict] = []

    @asynccontextmanager
    async def fake_session():
        yield object()

    async def fake_build(**kwargs):
        calls.append(kwargs)
        return {"total_bills_generated": 11, "total_amount": 68875}

    monkeypatch.setattr(housing_router, "get_collection", lambda name: jobs)
    monkeypatch.setattr(housing_router, "_build_maintenance_bills", fake_build)
    monkeypatch.setattr(module, "get_session_factory", lambda: fake_session)

    asyncio.run(
        module._run_billing_job(
            job_id="job-1", tenant_id="t-1", app_key="gruhamitra", payload={"month": 12, "year": 2026}, created_by="u-1"
        )
    )

    assert jobs.doc.get("status") == "completed", jobs.doc.get("error")
    assert jobs.doc.get("total_bills") == 11
    assert calls and calls[0]["tenant_id"] == "t-1" and calls[0]["replace_existing"] is True


def _run_job(monkeypatch, payload, post_result=None, post_exc=None):
    jobs = _Jobs()
    post_calls: list[dict] = []

    @asynccontextmanager
    async def fake_session():
        yield object()

    async def fake_build(**kwargs):
        return {"total_bills_generated": 11, "total_amount": 68875}

    async def fake_post(session, **kwargs):
        post_calls.append(kwargs)
        if post_exc:
            raise post_exc
        return post_result

    monkeypatch.setattr(housing_router, "get_collection", lambda name: jobs)
    monkeypatch.setattr(housing_router, "_build_maintenance_bills", fake_build)
    monkeypatch.setattr(maintenance_routes, "get_session_factory", lambda: fake_session)
    monkeypatch.setattr(maintenance_routes, "_post_unposted_bills", fake_post)
    asyncio.run(
        maintenance_routes._run_billing_job(
            job_id="job-1", tenant_id="t-1", app_key="gruhamitra", payload=payload, created_by="u-1"
        )
    )
    return jobs.doc, post_calls


def test_billing_job_auto_posts_when_requested(monkeypatch):
    doc, calls = _run_job(
        monkeypatch,
        {"month": 12, "year": 2026, "auto_post_to_accounting": True},
        post_result={"total_bills_generated": 11},
    )
    assert doc["status"] == "completed"
    assert doc["posted_bills"] == 11 and doc["post_error"] is None
    assert calls == [{"tenant_id": "t-1", "app_key": "gruhamitra", "month": 12, "year": 2026, "current_user": {"sub": "u-1"}}]


def test_billing_job_skips_posting_when_not_requested(monkeypatch):
    doc, calls = _run_job(monkeypatch, {"month": 12, "year": 2026, "auto_post_to_accounting": False})
    assert doc["status"] == "completed" and doc["posted_bills"] is None
    assert calls == []


def test_billing_job_keeps_bills_when_posting_fails(monkeypatch):
    from fastapi import HTTPException

    doc, _ = _run_job(
        monkeypatch,
        {"month": 12, "year": 2026, "auto_post_to_accounting": True},
        post_exc=HTTPException(status_code=400, detail="Cannot post maintenance bills for flats without active onboarded members: A-304"),
    )
    assert doc["status"] == "completed" and doc["total_bills"] == 11
    assert "A-304" in doc["post_error"]
