from fastapi.testclient import TestClient

import pytest

import app.core.platform_owner.router as platform_owner_router
import app.core.platform_owner.service as platform_owner_service
from app.core.auth.dependencies import get_current_user
from app.main import app


TENANT_ROWS = [
    {
        "tenant_id": "green-park-society",
        "display_name": "Green Park Society",
        "status": "active",
        "organization_type": "HOUSING",
        "enabled_modules": ["housing", "accounting"],
        "app_keys": ["gruhamitra"],
        "subscription_plan": "pro",
        "created_at": "2026-11-01T10:00:00+05:30",
    },
    {
        "tenant_id": "temple-1",
        "display_name": "Temple One",
        "status": "active",
        "organization_type": "TEMPLE",
        "enabled_modules": ["temple"],
        "app_keys": ["mandirmitra"],
        "subscription_plan": "free",
    },
    {
        "tenant_id": "lake-view-apartments",
        "display_name": "Lake View Apartments",
        "status": "inactive",
        "organization_type": "HOUSING",
        "enabled_modules": ["housing"],
        "app_keys": "GruhaMitra",
        "subscription_plan": "free",
    },
]


def _fake_list_tenants(calls: list):
    async def fake(*, status: str | None = None, limit: int = 200):
        calls.append({"status": status, "limit": limit})
        return [row for row in TENANT_ROWS if not status or row["status"] == status]

    return fake


@pytest.mark.asyncio
async def test_list_platform_tenants_filters_by_app(monkeypatch):
    calls: list = []
    monkeypatch.setattr(platform_owner_service, "list_tenants", _fake_list_tenants(calls))

    result = await platform_owner_service.list_platform_tenants(app_key="GruhaMitra")

    assert calls == [{"status": None, "limit": platform_owner_service.TENANT_DIRECTORY_SCAN_LIMIT}]
    assert result["total"] == 2
    assert result["app_key"] == "gruhamitra"
    assert result["truncated"] is False
    assert [row["tenant_id"] for row in result["items"]] == ["green-park-society", "lake-view-apartments"]
    assert result["items"][0]["created_at"] == "2026-11-01T10:00:00+05:30"


@pytest.mark.asyncio
async def test_list_platform_tenants_filters_by_status_and_name(monkeypatch):
    calls: list = []
    monkeypatch.setattr(platform_owner_service, "list_tenants", _fake_list_tenants(calls))

    result = await platform_owner_service.list_platform_tenants(app_key="gruhamitra", status="active", q="park")

    assert calls[0]["status"] == "active"
    assert [row["tenant_id"] for row in result["items"]] == ["green-park-society"]

    empty = await platform_owner_service.list_platform_tenants(app_key="gruhamitra", q="nomatch")
    assert empty["total"] == 0 and empty["items"] == []


@pytest.mark.asyncio
async def test_list_platform_tenants_rejects_unknown_status(monkeypatch):
    monkeypatch.setattr(platform_owner_service, "list_tenants", _fake_list_tenants([]))
    with pytest.raises(ValueError):
        await platform_owner_service.list_platform_tenants(status="deleted")


def _as_user(role: str):
    return lambda: {"sub": "u@example.com", "role": role, "tenant_id": "platform", "app_key": "mitrabooks"}


def test_tenants_endpoint_allows_super_admin(monkeypatch):
    captured: dict = {}

    async def fake_list(*, app_key=None, status=None, q=None):
        captured.update(app_key=app_key, status=status, q=q)
        return {"total": 1, "items": [{"tenant_id": "green-park-society"}]}

    monkeypatch.setattr(platform_owner_router, "list_platform_tenants", fake_list)
    app.dependency_overrides[get_current_user] = _as_user("super_admin")
    try:
        response = TestClient(app).get("/api/v1/platform-owner/tenants?app_key=gruhamitra&status=active")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert captured == {"app_key": "gruhamitra", "status": "active", "q": None}


def test_tenants_endpoint_rejects_tenant_admin(monkeypatch):
    async def fake_list(**_kwargs):
        raise AssertionError("Tenant admin must not reach the tenant directory")

    monkeypatch.setattr(platform_owner_router, "list_platform_tenants", fake_list)
    app.dependency_overrides[get_current_user] = _as_user("tenant_admin")
    try:
        response = TestClient(app).get("/api/v1/platform-owner/tenants?app_key=gruhamitra")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 403


def test_tenants_endpoint_bad_status_is_400(monkeypatch):
    monkeypatch.setattr(platform_owner_service, "list_tenants", _fake_list_tenants([]))
    app.dependency_overrides[get_current_user] = _as_user("super_admin")
    try:
        response = TestClient(app).get("/api/v1/platform-owner/tenants?status=deleted")
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    assert response.status_code == 400
