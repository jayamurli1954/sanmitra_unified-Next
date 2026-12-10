"""Public GruhaMitra society endpoints must only see active GruhaMitra societies.

They need no login, so they must never list or accept other customers'
organisations (temples, law/CA firms, businesses).
"""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.modules.housing_compat.service as housing_service
from app.main import app
from app.modules.housing_compat.schemas import PublicJoinRequestCreate

TENANTS = {
    "sarvajit-heights": {"tenant_id": "sarvajit-heights", "display_name": "Sarvajit Heights", "status": "active",
                         "app_keys": ["gruhamitra"], "organization_type": "HOUSING", "city": "Bengaluru"},
    "old-society": {"tenant_id": "old-society", "display_name": "Old Society", "status": "active",
                    "app_keys": [], "organization_type": "HOUSING"},
    "closed-society": {"tenant_id": "closed-society", "display_name": "Closed Society", "status": "inactive",
                       "app_keys": ["gruhamitra"], "organization_type": "HOUSING"},
    "demo-temple": {"tenant_id": "demo-temple", "display_name": "Demo Temple", "status": "active",
                    "app_keys": ["mandirmitra"], "organization_type": "TEMPLE"},
    "alpha-ca": {"tenant_id": "alpha-ca", "display_name": "Alpha & Co Chartered Accountants", "status": "active",
                 "app_keys": ["mitrabooks"], "organization_type": "PROFESSIONAL"},
}


@pytest.fixture
def tenants(monkeypatch):
    async def fake_list_tenants(*, status=None, limit=200):
        return [t for t in TENANTS.values() if not status or t["status"] == status]

    async def fake_get_tenant(tenant_id):
        return TENANTS.get(tenant_id)

    monkeypatch.setattr(housing_service, "list_tenants", fake_list_tenants)
    monkeypatch.setattr(housing_service, "get_tenant", fake_get_tenant)


@pytest.mark.asyncio
async def test_search_lists_only_active_gruhamitra_societies(tenants):
    rows = await housing_service.search_societies()
    assert sorted(row["id"] for row in rows) == ["old-society", "sarvajit-heights"]


@pytest.mark.asyncio
async def test_search_by_name_cannot_find_other_customers(tenants):
    assert await housing_service.search_societies(q="alpha") == []
    assert await housing_service.search_societies(q="temple") == []
    assert [row["id"] for row in await housing_service.search_societies(q="sarvajit")] == ["sarvajit-heights"]


@pytest.mark.asyncio
@pytest.mark.parametrize("society_id", ["demo-temple", "alpha-ca", "closed-society", "missing"])
async def test_get_society_404_for_non_societies(tenants, society_id):
    with pytest.raises(HTTPException) as exc:
        await housing_service.get_society(society_id=society_id)
    assert exc.value.status_code == 404
    assert exc.value.detail == "Society not found"


@pytest.mark.asyncio
async def test_get_society_returns_gruhamitra_society(tenants):
    row = await housing_service.get_society(society_id="sarvajit-heights")
    assert row["name"] == "Sarvajit Heights"


@pytest.mark.asyncio
async def test_join_request_rejected_for_non_society_without_insert(tenants, monkeypatch):
    def no_collection(_name):
        raise AssertionError("must not touch join requests for a non-society")

    monkeypatch.setattr(housing_service, "get_collection", no_collection)
    with pytest.raises(HTTPException) as exc:
        await housing_service.create_public_join_request(
            society_id="alpha-ca",
            payload=PublicJoinRequestCreate(full_name="Someone", email="x@example.com", mobile="9999999999"),
        )
    assert exc.value.status_code == 404


def test_public_endpoints_scope_over_http(tenants, monkeypatch):
    async def fake_units(*, society_id, app_key="gruhamitra"):
        return [{"id": f"{society_id}:A-101", "unit_label": "A-101"}]

    import app.modules.housing_compat.routes.settings_flats as settings_flats

    monkeypatch.setattr(settings_flats, "list_society_units", fake_units)
    client = TestClient(app)

    search = client.get("/api/v1/v2/societies/search")
    assert search.status_code == 200
    assert sorted(row["id"] for row in search.json()) == ["old-society", "sarvajit-heights"]

    assert client.get("/api/v1/v2/societies/demo-temple").status_code == 404
    assert client.get("/api/v1/society/alpha-ca").status_code == 404
    assert client.get("/api/v1/v2/societies/sarvajit-heights").status_code == 200

    assert client.get("/api/v1/v2/societies/alpha-ca/units").status_code == 404
    assert client.get("/api/v1/v2/societies/sarvajit-heights/units").json()[0]["unit_label"] == "A-101"
