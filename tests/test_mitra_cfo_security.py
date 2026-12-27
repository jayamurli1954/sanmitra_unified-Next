"""Security regression tests for the MitraCFO router.

Covers two guarantees:
1. Every /api/v1/cfo route requires a finance role; anything that stores data or
   changes a status requires a write role (viewer / ca_viewer are read-only).
2. The workbook upload refuses oversized bodies without buffering them.

These tests use fakes only: no database, MongoDB or network is needed.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.core.modules.dependencies as module_deps
from app.core.auth.dependencies import get_current_user
from app.db.postgres import get_async_session
from app.modules.mitra_cfo import router as cfo_router_module
from app.modules.mitra_cfo.ingestion.workbook_security import MAX_UPLOAD_BYTES

BASE = "/api/v1/cfo"

# Routes that store data or change a status: (method, path template, example path)
WRITE_ROUTES = [
    ("POST", "/snapshots/upload-xlsx", "/snapshots/upload-xlsx"),
    ("POST", "/snapshots/sync-erp", "/snapshots/sync-erp"),
    ("POST", "/warnings/sync", "/warnings/sync"),
    ("POST", "/actions", "/actions"),
    ("PATCH", "/actions/{action_id}/status", "/actions/00000000-0000-0000-0000-000000000001/status"),
    ("POST", "/compliance", "/compliance"),
    ("PATCH", "/compliance/{obligation_id}/status", "/compliance/00000000-0000-0000-0000-000000000001/status"),
]


def _user(role: str) -> dict:
    return {
        "sub": "user-1",
        "tenant_id": "tenant-1",
        "role": role,
        "app_key": "mitracfo",
    }


@pytest.fixture
def make_client(monkeypatch):
    """Return a function that builds a TestClient acting as a user with the given role."""

    async def fake_get_tenant(tenant_id: str):
        return {
            "tenant_id": tenant_id,
            "organization_type": "BUSINESS",
            "enabled_modules": ["mitra_cfo", "accounting"],
        }

    async def fake_session():
        # Role and size checks must reject a request before any database use.
        yield object()

    monkeypatch.setattr(module_deps, "get_tenant", fake_get_tenant)

    def _make(role: str) -> TestClient:
        app = FastAPI()
        app.include_router(cfo_router_module.router, prefix="/api/v1")
        app.dependency_overrides[get_current_user] = lambda: _user(role)
        app.dependency_overrides[get_async_session] = fake_session
        return TestClient(app)

    return _make


# ---------------------------------------------------------------------------
# 1. Role enforcement
# ---------------------------------------------------------------------------


def test_every_cfo_route_uses_a_role_gate_and_writes_use_the_writer():
    write_templates = {(m, path) for m, path, _ in WRITE_ROUTES}
    checked = 0
    for route in cfo_router_module.router.routes:
        calls = [d.call for d in route.dependant.dependencies]
        for method in route.methods:
            expected = (
                cfo_router_module._cfo_writer
                if (method, route.path.removeprefix("/cfo")) in write_templates
                else cfo_router_module._cfo_reader
            )
            assert expected in calls, f"{method} {route.path} is missing its role gate"
            checked += 1
    assert checked >= 24


@pytest.mark.parametrize("role", ["viewer", "ca_viewer"])
@pytest.mark.parametrize("method,_template,path", WRITE_ROUTES)
def test_read_only_roles_cannot_write(make_client, role, method, _template, path):
    client = make_client(role)
    response = client.request(method, f"{BASE}{path}", json={})
    assert response.status_code == 403, response.text


@pytest.mark.parametrize("role", ["operator", "hr_manager", "payroll_auditor", "employee_self"])
def test_non_finance_roles_cannot_even_read(make_client, role):
    response = make_client(role).get(f"{BASE}/health")
    assert response.status_code == 403


@pytest.mark.parametrize("role", ["viewer", "ca_viewer", "accountant", "tenant_admin", "super_admin"])
def test_finance_roles_can_read(make_client, role):
    response = make_client(role).get(f"{BASE}/health")
    assert response.status_code == 200, response.text


# ---------------------------------------------------------------------------
# 2. Bounded upload
# ---------------------------------------------------------------------------


def test_upload_rejects_declared_oversize_before_reading_body(make_client):
    client = make_client("accountant")
    response = client.post(
        f"{BASE}/snapshots/upload-xlsx",
        content=b"x" * (MAX_UPLOAD_BYTES + 1),
        headers={"X-Filename": "big.xlsx"},
    )
    assert response.status_code == 413


def test_upload_rejects_oversize_stream_without_content_length(make_client):
    client = make_client("accountant")
    chunk = b"x" * 65536
    chunks_needed = (MAX_UPLOAD_BYTES // len(chunk)) + 2

    def body():
        for _ in range(chunks_needed):
            yield chunk

    response = client.post(
        f"{BASE}/snapshots/upload-xlsx",
        content=body(),  # generator -> chunked upload, so no Content-Length header
        headers={"X-Filename": "big.xlsx"},
    )
    assert response.status_code == 413


def test_upload_normal_path_still_rejects_non_workbook_with_422(make_client):
    client = make_client("accountant")
    response = client.post(
        f"{BASE}/snapshots/upload-xlsx",
        content=b"this is not an xlsx file",
        headers={"X-Filename": "notes.xlsx"},
    )
    assert response.status_code == 422


def test_upload_empty_body_is_400(make_client):
    client = make_client("tenant_admin")
    response = client.post(
        f"{BASE}/snapshots/upload-xlsx",
        content=b"",
        headers={"X-Filename": "empty.xlsx"},
    )
    assert response.status_code == 400
