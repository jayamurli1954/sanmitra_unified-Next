"""Tests for MitraCFO's three-way MSME status (True / False / unknown).

A source that never declares MSME status must not be stored as "not MSME".
No database, MongoDB or network is needed.
"""

from __future__ import annotations

import asyncio
import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.core.modules.dependencies as module_deps
from app.core.auth.dependencies import get_current_user
from app.db.postgres import get_async_session
from app.modules.mitra_cfo import erp_sync
from app.modules.mitra_cfo import router as cfo_router_module
from app.modules.mitra_cfo.ingestion.schemas import (
    ApAgingItemSchemaV1,
    build_snapshot_v1,
    parse_optional_bool,
)

_SUMMARY = {
    "company_name": "Demo Traders Pvt Ltd",
    "as_of_date": "2026-12-26",
    "financial_year_start": "2026-04-01",
    "currency": "INR",
}


def _ap_row(**extra):
    return {
        "side": "payables",
        "party": "Beta Supplies",
        "bill_no": "BILL-1",
        "bill_date": date(2026, 11, 10),
        "due_date": date(2026, 12, 10),
        "pending_amount": "80000.00",
        **extra,
    }


# ---------------------------------------------------------------------------
# parsing and schema
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("maybe", None),
        (True, True),
        (False, False),
        ("Y", True),
        ("yes", True),
        ("TRUE", True),
        ("1", True),
        ("N", False),
        ("no", False),
        ("false", False),
        ("0", False),
    ],
)
def test_parse_optional_bool(raw, expected):
    assert parse_optional_bool(raw) is expected


def test_ap_item_msme_status_defaults_to_unknown():
    item = ApAgingItemSchemaV1(
        party="Beta",
        bill_no="B-1",
        bill_date=date(2026, 11, 10),
        pending_amount=Decimal("100.00"),
    )
    assert item.is_msme is None


def test_builder_keeps_unknown_distinct_from_declared_values():
    snap = build_snapshot_v1(
        _SUMMARY,
        [
            _ap_row(bill_no="B-UNKNOWN"),
            _ap_row(bill_no="B-YES", is_msme="Y"),
            _ap_row(bill_no="B-NO", is_msme=False),
        ],
        source_type="api_sync",
    )
    by_bill = {item.bill_no: item.is_msme for item in snap.ap_aging}
    assert by_bill == {"B-UNKNOWN": None, "B-YES": True, "B-NO": False}


# ---------------------------------------------------------------------------
# ERP sync: real open-item rows carry no is_msme field
# ---------------------------------------------------------------------------


def _patch_erp(monkeypatch, ap_items):
    async def fake_dashboard(session, *, tenant_id, app_key, accounting_entity_id="primary", as_of=None):
        return {"as_of": as_of.isoformat(), "cash_and_bank": "10000.00"}

    async def fake_list_open_items(*, kind, **kwargs):
        return {"items": ap_items if kind == "payable" else []}

    async def fake_party_names(**kwargs):
        return {"vend-1": "Beta Supplies"}

    monkeypatch.setattr(erp_sync, "get_business_dashboard", fake_dashboard)
    monkeypatch.setattr(erp_sync.allocation_service, "list_open_items", fake_list_open_items)
    monkeypatch.setattr(erp_sync, "_load_party_names", fake_party_names)


# This is the shape allocation_service.list_open_items really returns (no is_msme key).
_REAL_SHAPE_AP_ROW = {
    "open_item_id": "bill-1",
    "open_item_number": "BILL-99",
    "party_id": "vend-1",
    "item_date": "2026-11-10",
    "due_date": "2026-12-10",
    "total": "80000.00",
    "allocated": "0.00",
    "outstanding": "80000.00",
}


def _sync(monkeypatch, ap_items):
    _patch_erp(monkeypatch, ap_items)
    return asyncio.run(
        erp_sync.build_snapshot_from_erp(
            object(),
            tenant_id="tenant-1",
            app_key="mitracfo",
            company_name="Demo Traders Pvt Ltd",
            as_of=date(2026, 12, 26),
        )
    )


def test_erp_sync_leaves_msme_unknown_for_real_row_shape(monkeypatch):
    snap = _sync(monkeypatch, [dict(_REAL_SHAPE_AP_ROW)])
    assert snap.ap_aging[0].is_msme is None


def test_erp_sync_honours_msme_flag_when_a_source_provides_it(monkeypatch):
    snap = _sync(monkeypatch, [{**_REAL_SHAPE_AP_ROW, "is_msme": True}])
    assert snap.ap_aging[0].is_msme is True


def test_quality_issue_reports_unknown_msme_count(monkeypatch):
    snap = _sync(
        monkeypatch,
        [
            dict(_REAL_SHAPE_AP_ROW),
            {**_REAL_SHAPE_AP_ROW, "open_item_number": "BILL-100", "is_msme": False},
        ],
    )
    issues = erp_sync.snapshot_quality_issues(snap)
    assert len(issues) == 1
    issue = issues[0]
    assert issue["code"] == "MSME_STATUS_UNKNOWN"
    assert issue["severity"] == "warning"
    assert issue["field_name"] == "is_msme"
    assert "1 of 2" in issue["message"]


def test_quality_issue_absent_when_every_msme_status_is_declared(monkeypatch):
    snap = _sync(monkeypatch, [{**_REAL_SHAPE_AP_ROW, "is_msme": False}])
    assert erp_sync.snapshot_quality_issues(snap) == []


def test_quality_issue_absent_when_there_are_no_supplier_bills(monkeypatch):
    snap = _sync(monkeypatch, [])
    assert erp_sync.snapshot_quality_issues(snap) == []


# ---------------------------------------------------------------------------
# The sync-erp route must pass the warning on to persistence
# ---------------------------------------------------------------------------


def test_sync_erp_route_records_the_msme_warning(monkeypatch):
    async def fake_get_tenant(tenant_id: str):
        return {
            "tenant_id": tenant_id,
            "organization_type": "BUSINESS",
            "enabled_modules": ["mitra_cfo", "accounting"],
        }

    async def fake_session():
        yield object()

    async def fake_build(session, **kwargs):
        return build_snapshot_v1(_SUMMARY, [_ap_row()], source_type="api_sync")

    captured = {}

    async def fake_persist(session, **kwargs):
        captured.update(kwargs)
        return {"upload_id": "u-1"}

    monkeypatch.setattr(module_deps, "get_tenant", fake_get_tenant)
    monkeypatch.setattr(cfo_router_module.erp_sync, "build_snapshot_from_erp", fake_build)
    monkeypatch.setattr(cfo_router_module.service, "persist_snapshot_v1", fake_persist)

    app = FastAPI()
    app.include_router(cfo_router_module.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: {
        "sub": "user-1",
        "tenant_id": "tenant-1",
        "role": "accountant",
        "app_key": "mitracfo",
    }
    app.dependency_overrides[get_async_session] = fake_session

    response = TestClient(app).post(
        "/api/v1/cfo/snapshots/sync-erp", json={"company_name": "Demo Traders Pvt Ltd"}
    )
    assert response.status_code == 201, response.text
    assert [i["code"] for i in captured["issues"]] == ["MSME_STATUS_UNKNOWN"]


# ---------------------------------------------------------------------------
# Migration chain
# ---------------------------------------------------------------------------


def _load_migrations():
    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    loaded = {}
    for path in sorted(versions.glob("*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded[module.revision] = module
    return loaded


def test_migration_0014_follows_0013_and_history_has_a_single_head():
    migrations = _load_migrations()
    assert migrations["20261227_0014"].down_revision == "20261226_0013"
    parents = [m.down_revision for m in migrations.values() if m.down_revision]
    assert len(parents) == len(set(parents)), "two migrations share a parent (branched history)"
    heads = [rev for rev in migrations if rev not in parents]
    assert heads == ["20261227_0014"]
