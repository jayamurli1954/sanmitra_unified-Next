"""GruhaMitra 'Import Demo Data': demo-tenant gate, full run and safe re-run."""

from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.accounting.models import Account, JournalLine
from app.accounting.models.base import Base
from app.modules.housing_compat import demo_seed

DEMO = "gruhamitra-demo-society"
TODAY = date(2026, 12, 10)


@pytest.mark.asyncio
async def test_refuses_non_demo_tenant():
    with pytest.raises(HTTPException) as exc:
        await demo_seed.import_demo_society(
            None, tenant_id="sarvajit-heights", app_key="gruhamitra", created_by="u1", today=TODAY
        )
    assert exc.value.status_code == 403


def test_demo_tenant_allowlist():
    assert demo_seed.is_demo_tenant(DEMO)
    assert not demo_seed.is_demo_tenant("sarvajit-heights")
    assert not demo_seed.is_demo_tenant("")


@pytest.mark.asyncio
async def test_full_import_is_balanced_and_rerun_adds_nothing(monkeypatch):
    mongomock_motor = pytest.importorskip("mongomock_motor")
    pytest.importorskip("aiosqlite")
    import app.db.mongo as mongo

    db = mongomock_motor.AsyncMongoMockClient()["demo_seed_test"]
    monkeypatch.setattr(mongo, "get_mongo_database", lambda: db)

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with maker() as session:
        first = await demo_seed.import_demo_society(
            session, tenant_id=DEMO, app_key="gruhamitra", created_by="u1", today=TODAY
        )
    assert first["imported"]["flats"] == 12
    assert first["imported"]["members"] == 11
    assert first["imported"]["bills"] == 11
    assert first["imported"]["payments"] == 7
    assert first["billed_period"] == {"month": 11, "year": 2026}

    flats = await db["housing_flats"].find({"tenant_id": DEMO}).to_list(50)
    vacant = [f["flat_number"] for f in flats if f["status"] == "vacant"]
    assert vacant == ["A-304"]
    # This month stays unbilled so Generate Bills can be demonstrated.
    assert await db["housing_maintenance_bills"].count_documents({"tenant_id": DEMO, "month": 12}) == 0

    async with maker() as session:
        second = await demo_seed.import_demo_society(
            session, tenant_id=DEMO, app_key="gruhamitra", created_by="u1", today=TODAY
        )
    assert second["imported"]["members"] == 0
    assert second["imported"]["payments"] == 0
    assert second["imported"]["expense_entries"] == 0
    assert "bills" not in second["imported"]
    assert await db["housing_maintenance_collections"].count_documents({"tenant_id": DEMO}) == 7

    async with maker() as session:
        debit = (await session.execute(select(func.sum(JournalLine.debit)))).scalar()
        credit = (await session.execute(select(func.sum(JournalLine.credit)))).scalar()
        advance = (
            await session.execute(
                select(func.sum(JournalLine.credit) - func.sum(JournalLine.debit))
                .join(Account, Account.id == JournalLine.account_id)
                .where(Account.code == "24001")
            )
        ).scalar()
    assert debit == credit
    assert float(advance) == 1000.0
    await engine.dispose()


@pytest.mark.asyncio
async def test_existing_partial_layout_is_completed_not_replaced(monkeypatch):
    mongomock_motor = pytest.importorskip("mongomock_motor")
    pytest.importorskip("aiosqlite")
    import app.db.mongo as mongo

    db = mongomock_motor.AsyncMongoMockClient()["demo_seed_partial"]
    monkeypatch.setattr(mongo, "get_mongo_database", lambda: db)
    old_ids = {}
    for number in ("A-101", "A-102", "A-201", "A-202"):
        old_ids[number] = f"old-{number}"
        await db["housing_flats"].insert_one(
            {"id": old_ids[number], "tenant_id": DEMO, "app_key": "gruhamitra", "flat_number": number, "status": "vacant"}
        )

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with maker() as session:
        result = await demo_seed.import_demo_society(
            session, tenant_id=DEMO, app_key="gruhamitra", created_by="u1", today=TODAY
        )
    await engine.dispose()

    flats = await db["housing_flats"].find({"tenant_id": DEMO}).to_list(50)
    assert len(flats) == 12
    # The flats that were already there are kept (same ids), not regenerated.
    assert {f["flat_number"]: f["id"] for f in flats if f["id"].startswith("old-")} == old_ids
    assert result["imported"]["bills"] == 11
    assert "7 of 11 flats paid" in result["message"]
