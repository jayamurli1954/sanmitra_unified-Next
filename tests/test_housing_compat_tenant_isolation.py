from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi import HTTPException, Request

from app.modules.housing_compat import router as housing_router
from app.modules.housing_compat import service as housing_service
from app.modules.housing_compat.schemas import (
    ArrearsTransferRequest,
    CompleteResidentRegistrationRequest,
    DamageClaimCreate,
    PublicJoinRequestCreate,
    SocietySettingsUpdate,
    WebPushSubscribeRequest,
    StaffCreateRequest,
    StaffUpdateRequest,
    FacilityCreateRequest,
    FacilityBookingCreateRequest,
)


class _AsyncCursor:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def sort(self, *_args, **_kwargs):
        return self

    async def to_list(self, length=None):
        return self.rows[:length] if length else self.rows


class _Collection:
    def __init__(self, name: str, rows: list[dict] | None = None):
        self.name = name
        self.rows = rows or []
        self.find_one_queries: list[dict] = []
        self.find_queries: list[dict] = []
        self.update_queries: list[dict] = []
        self.delete_queries: list[dict] = []
        self.inserted: list[dict] = []

    async def find_one(self, query, *args, **kwargs):
        self.find_one_queries.append(query)
        for row in self.rows:
            if _matches(row, query):
                return dict(row)
        return None

    def find(self, query, *args, **kwargs):
        self.find_queries.append(query)
        return _AsyncCursor([dict(row) for row in self.rows if _matches(row, query)])

    async def update_one(self, query, update, *args, **kwargs):
        self.update_queries.append(query)
        for row in self.rows:
            if _matches(row, query):
                row.update(update.get("$set") or {})
                return type("Result", (), {"matched_count": 1})()
        if kwargs.get("upsert") and not any(_matches(row, query) for row in self.rows):
            doc = dict(update.get("$setOnInsert") or {})
            doc.update(update.get("$set") or {})
            self.rows.append(doc)
        return type("Result", (), {"matched_count": 1})()

    async def delete_many(self, query):
        self.delete_queries.append(query)
        self.rows = [row for row in self.rows if not _matches(row, query)]
        return type("Result", (), {"deleted_count": 0})()

    async def count_documents(self, query):
        return sum(1 for row in self.rows if _matches(row, query))

    async def insert_one(self, doc):
        self.inserted.append(doc)
        self.rows.append(doc)
        return type("Result", (), {"inserted_id": "inserted"})()

    async def insert_many(self, docs):
        self.inserted.extend(docs)
        self.rows.extend(docs)
        return type("Result", (), {"inserted_ids": list(range(len(docs)))})()


class _SqlRows:
    def __init__(self, rows: list):
        self.rows = rows

    def all(self):
        return self.rows


class _ExpenseAccountSession:
    def __init__(self, account_rows: list[tuple[str, str]]):
        self.account_rows = account_rows
        self.calls = 0

    async def execute(self, _stmt):
        self.calls += 1
        if self.calls == 1:
            return _SqlRows([])
        return _SqlRows(self.account_rows)


def test_expense_period_matching_accepts_explicit_month_and_two_digit_year_narration():
    assert housing_router._matches_expense_period(
        {"expense_month": "April, 2026", "narration": "Posted on 26 May"},
        month=4,
        year=2026,
    )
    assert housing_router._matches_expense_period(
        {"narration": "Electricity charges paid for the month of April 26"},
        month=4,
        year=2026,
    )
    assert housing_router._matches_expense_period(
        {"description": "Salary paid to watchman for Apr. 26"},
        month=4,
        year=2026,
    )
    assert not housing_router._matches_expense_period(
        {"expense_month": "May, 2026", "narration": "Electricity charges paid for the month of May 26"},
        month=4,
        year=2026,
    )


@pytest.mark.asyncio
async def test_expense_accounts_classify_water_from_voucher_text_and_split_same_code(monkeypatch):
    txns = _Collection(
        "mb_transactions",
        rows=[
            {
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "voucher_type": "payment",
                "expense_month": "April, 2026",
                "voucher_number": "PV-000001",
                "narration": "being water supply charges paid to Ramanna for 25 tanker for the month of Ap",
                "lines": [{"account_code": "54001", "description": "Generic Expense", "debit": 15000}],
            },
            {
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "voucher_type": "payment",
                "expense_month": "April, 2026",
                "voucher_number": "PV-000002",
                "narration": "salary paid to watchman for Apr 26",
                "lines": [{"account_code": "54001", "description": "Generic Expense", "debit": 15000}],
            },
        ],
    )

    monkeypatch.setattr(housing_router, "get_collection", lambda name: txns)

    rows = await housing_router._expense_accounts_for_period(
        _ExpenseAccountSession([("54001", "Generic Expense")]),
        tenant_id="society-1",
        app_key="gruhamitra",
        month=4,
        year=2026,
    )

    water_rows = [row for row in rows if row["is_water"]]
    fixed_rows = [row for row in rows if not row["is_water"]]
    assert len(water_rows) == 1
    assert len(fixed_rows) == 1
    assert water_rows[0]["account_code"] == "54001"
    assert water_rows[0]["total_amount"] == 15000
    assert fixed_rows[0]["account_code"] == "54001"
    assert fixed_rows[0]["total_amount"] == 15000


@pytest.mark.asyncio
async def test_maintenance_generation_requires_active_members_before_replacing_bills(monkeypatch):
    bills = _Collection(
        "housing_maintenance_bills",
        rows=[
            {
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "month": 4,
                "year": 2026,
                "flat_number": "A-101",
            }
        ],
    )

    async def flats_without_members(**_kwargs):
        return [
            {"id": "flat-1", "flat_number": "A-101", "area_sqft": 1000},
            {"id": "flat-2", "flat_number": "A-102", "area_sqft": 1000},
        ]

    monkeypatch.setattr(housing_router, "list_flats", flats_without_members)

    async def no_occupants(**_kwargs):
        return {}

    monkeypatch.setattr(housing_router, "_flat_occupants_map", no_occupants)
    monkeypatch.setattr(housing_router, "_maintenance_collections", lambda: (bills, _Collection("reversals")))

    with pytest.raises(HTTPException) as exc_info:
        await housing_router._build_maintenance_bills(
            tenant_id="society-1",
            app_key="gruhamitra",
            payload={"month": 4, "year": 2026},
            current_user={"sub": "admin"},
            session=object(),
        )

    assert exc_info.value.status_code == 400
    assert "active onboarded members" in str(exc_info.value.detail)
    assert bills.delete_queries == []


@pytest.mark.asyncio
async def test_maintenance_generation_bills_only_member_assigned_flats(monkeypatch):
    bills = _Collection("housing_maintenance_bills")
    async def mixed_flats(**_kwargs):
        return [
            {"id": "flat-1", "flat_number": "A-101", "area_sqft": 1000},
            {"id": "flat-2", "flat_number": "A-102", "area_sqft": 1000},
        ]

    monkeypatch.setattr(housing_router, "list_flats", mixed_flats)

    async def one_occupied_flat(**_kwargs):
        return {"A-101": 3}

    async def no_expenses(*_args, **_kwargs):
        return []

    async def empty_settings(**_kwargs):
        return {}

    monkeypatch.setattr(housing_router, "_flat_occupants_map", one_occupied_flat)
    monkeypatch.setattr(housing_router, "_expense_accounts_for_period", no_expenses)
    monkeypatch.setattr(housing_router, "get_society_settings", empty_settings)
    monkeypatch.setattr(housing_router, "_maintenance_collections", lambda: (bills, _Collection("reversals")))

    result = await housing_router._build_maintenance_bills(
        tenant_id="society-1",
        app_key="gruhamitra",
        payload={"month": 4, "year": 2026, "override_sqft_rate": 2},
        current_user={"sub": "admin"},
        session=object(),
    )

    assert result["total_bills_generated"] == 1
    assert bills.inserted[0]["flat_number"] == "A-101"
    assert bills.inserted[0]["breakdown"]["inmates_used"] == 3


@pytest.mark.asyncio
async def test_maintenance_generation_uses_exact_water_rate_fixed_expenses_and_settings(monkeypatch):
    bills = _Collection("housing_maintenance_bills")
    flat_numbers = ["A-101", "A-102", "A-103", "A-201", "A-202", "A-203", "A-301", "A-302", "A-303"]
    occupants = {
        "A-101": 5,
        "A-102": 6,
        "A-103": 6,
        "A-201": 6,
        "A-202": 6,
        "A-203": 6,
        "A-301": 6,
        "A-302": 6,
        "A-303": 5,
    }

    async def nine_flats(**_kwargs):
        return [
            {"id": f"flat-{idx}", "flat_number": flat_number, "area_sqft": 1000}
            for idx, flat_number in enumerate(flat_numbers, start=1)
        ]

    async def occupant_counts(**_kwargs):
        return occupants

    async def period_expenses(*_args, **_kwargs):
        return [
            {"account_code": "53007", "account_name": "Water Supply Expense", "total_amount": 15000, "is_water": True},
            {"account_code": "53002", "account_name": "Electricity Expense", "total_amount": 7256, "is_water": False},
            {"account_code": "52001", "account_name": "Watchman Salary", "total_amount": 15000, "is_water": False},
        ]

    async def billing_settings(**_kwargs):
        return {
            "sinking_fund_rate": 100,
            "repair_fund_rate": 200,
            "association_fund_rate": 50,
            "corpus_fund_rate": 25,
        }

    monkeypatch.setattr(housing_router, "list_flats", nine_flats)
    monkeypatch.setattr(housing_router, "_flat_occupants_map", occupant_counts)
    monkeypatch.setattr(housing_router, "_expense_accounts_for_period", period_expenses)
    monkeypatch.setattr(housing_router, "get_society_settings", billing_settings)
    monkeypatch.setattr(housing_router, "_maintenance_collections", lambda: (bills, _Collection("reversals")))

    result = await housing_router._build_maintenance_bills(
        tenant_id="society-1",
        app_key="gruhamitra",
        payload={"month": 4, "year": 2026, "selected_fixed_expense_codes": []},
        current_user={"sub": "admin"},
        session=object(),
    )

    first_bill = bills.inserted[0]
    assert result["total_bills_generated"] == 9
    assert result["ledger_water_total"] == 15000
    assert result["selected_fixed_expenses_total"] == 22256
    assert first_bill["flat_number"] == "A-101"
    assert first_bill["water_amount"] == 1442.31
    assert first_bill["fixed_amount"] == 2472.89
    assert first_bill["sinking_fund_amount"] == 100
    assert first_bill["repair_fund_amount"] == 200
    assert first_bill["association_fund_amount"] == 50
    assert first_bill["corpus_fund_amount"] == 25
    assert first_bill["breakdown"]["total_inmates"] == 52
    assert first_bill["breakdown"]["water_per_person_rate"] == 288.4615


@pytest.mark.asyncio
async def test_maintenance_posting_rejects_bills_without_active_members(monkeypatch):
    bills = _Collection(
        "housing_maintenance_bills",
        rows=[
            {
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "id": "bill-1",
                "month": 4,
                "year": 2026,
                "flat_number": "A-101",
                "status": "generated",
                "is_posted": False,
                "amount": 1000,
            }
        ],
    )
    posted: list[dict] = []

    async def no_occupants(**_kwargs):
        return {}

    async def fake_post(**kwargs):
        posted.append(kwargs)
        return 1

    monkeypatch.setattr(
        housing_router,
        "resolve_gruha_tenant",
        lambda **_kwargs: type("TenantContext", (), {"tenant_id": "society-1", "app_key": "gruhamitra"})(),
    )
    monkeypatch.setattr(housing_router, "_maintenance_collections", lambda: (bills, _Collection("reversals")))
    monkeypatch.setattr(housing_router, "_flat_occupants_map", no_occupants)
    monkeypatch.setattr(housing_router, "_post_maintenance_bill_to_accounting", fake_post)

    with pytest.raises(HTTPException) as exc_info:
        await housing_router.maintenance_post_bills(
            {"month": 4, "year": 2026},
            session=object(),
            current_user={"sub": "admin"},
        )

    assert exc_info.value.status_code == 400
    assert "without active onboarded members" in str(exc_info.value.detail)
    assert posted == []
    assert bills.update_queries == []


@pytest.mark.asyncio
async def test_maintenance_bill_posts_total_to_member_dues_income(monkeypatch):
    captured: dict[str, object] = {}

    async def fake_account_ids(_session, *, tenant_id, app_key, codes):
        captured["tenant_id"] = tenant_id
        captured["app_key"] = app_key
        captured["codes"] = set(codes)
        return {"12001": 1, "41001": 2}

    async def fake_post_journal_entry(_session, **kwargs):
        captured["payload"] = kwargs["payload"]
        captured["idempotency_key"] = kwargs["idempotency_key"]
        return type("Entry", (), {"id": 99})(), True

    monkeypatch.setattr(housing_router, "_account_ids_by_code", fake_account_ids)
    monkeypatch.setattr(housing_router, "post_journal_entry", fake_post_journal_entry)

    journal_id = await housing_router._post_maintenance_bill_to_accounting(
        object(),
        tenant_id="society-1",
        app_key="gruhamitra",
        bill={
            "id": "bill-1",
            "flat_number": "A-101",
            "month": 4,
            "year": 2026,
            "amount": 5415.20,
            "fixed_amount": 2472.89,
            "water_amount": 1442.31,
            "sinking_fund_amount": 500,
            "repair_fund_amount": 500,
            "association_fund_amount": 500,
        },
        current_user={"sub": "admin-1"},
    )

    lines = captured["payload"].lines
    assert journal_id == 99
    assert captured["codes"] == {"12001", "41001"}
    assert lines[0].account_id == 1
    assert lines[0].debit == Decimal("5415.20")
    assert lines[0].credit == Decimal("0.00")
    assert lines[1].account_id == 2
    assert lines[1].debit == Decimal("0.00")
    assert lines[1].credit == Decimal("5415.20")
    assert captured["idempotency_key"] == "gruhamitra:society-1:gruhamitra:maintenance-bill:bill-1"


@pytest.mark.asyncio
async def test_society_settings_routes_use_gruhamitra_header_context(monkeypatch):
    calls: list[dict] = []

    async def fake_get_society_settings(**kwargs):
        calls.append({"op": "get", **kwargs})
        return {"tenant_id": kwargs["tenant_id"], "app_key": kwargs["app_key"], "blocks_config": []}

    async def fake_save_society_settings(**kwargs):
        calls.append({"op": "save", **kwargs})
        return {
            "tenant_id": kwargs["tenant_id"],
            "app_key": kwargs["app_key"],
            "blocks_config": [],
            "sinking_fund_rate": 100,
        }

    monkeypatch.setattr(housing_router, "get_society_settings", fake_get_society_settings)
    monkeypatch.setattr(housing_router, "save_society_settings", fake_save_society_settings)

    await housing_router.society_settings_get(
        current_user={"tenant_id": "default", "app_key": "mitrabooks", "role": "super_admin"},
        x_tenant_id="society-1",
        x_app_key="gruhamitra",
    )
    await housing_router.society_settings_patch(
        payload=SocietySettingsUpdate(sinking_fund_rate=100),
        current_user={"tenant_id": "default", "app_key": "mitrabooks", "role": "super_admin"},
        x_tenant_id="society-1",
        x_app_key="gruhamitra",
    )

    assert calls[0]["tenant_id"] == "society-1"
    assert calls[0]["app_key"] == "gruhamitra"
    assert calls[1]["tenant_id"] == "society-1"
    assert calls[1]["app_key"] == "gruhamitra"


def _matches(row: dict, query: dict) -> bool:
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(row, clause) for clause in expected):
                return False
            continue
        value = row.get(key)
        if isinstance(expected, dict):
            if "$exists" in expected:
                if (key in row) is not bool(expected["$exists"]):
                    return False
            if "$in" in expected and value not in expected["$in"]:
                return False
            if "$ne" in expected and value == expected["$ne"]:
                return False
            if "$lt" in expected and not (value < expected["$lt"]):
                return False
            if "$lte" in expected and not (value <= expected["$lte"]):
                return False
            if "$gt" in expected and not (value > expected["$gt"]):
                return False
            if "$gte" in expected and not (value >= expected["$gte"]):
                return False
        elif value != expected:
            return False
    return True


@pytest.mark.asyncio
async def test_society_settings_and_generated_flats_are_scoped_by_app_key(monkeypatch):
    settings = _Collection("housing_society_settings")
    flats = _Collection(
        "housing_flats",
        rows=[
            {"tenant_id": "society-1", "app_key": "other-app", "flat_number": "X-101"},
            {"tenant_id": "society-1", "app_key": "gruhamitra", "flat_number": "A-101"},
        ],
    )
    collections = {
        housing_service.SOCIETY_SETTINGS: settings,
        housing_service.FLATS: flats,
    }
    monkeypatch.setattr(housing_service, "get_collection", lambda name: collections[name])

    payload = SocietySettingsUpdate(blocks_config=[{"name": "B", "floors": 1, "flatsPerFloor": 1}])
    row = await housing_service.save_society_settings(tenant_id="society-1", app_key="gruhamitra", payload=payload)

    assert settings.find_one_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra"}
    assert settings.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra"}
    assert flats.delete_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra"}
    assert flats.inserted[0]["app_key"] == "gruhamitra"
    assert row["app_key"] == "gruhamitra"


@pytest.mark.asyncio
async def test_public_membership_paths_are_limited_to_gruhamitra_app_key(monkeypatch):
    now = datetime.now(timezone.utc)
    joins = _Collection(
        "housing_membership_requests",
        rows=[
            {
                "id": "m-other",
                "society_id": "society-1",
                "app_key": "other-app",
                "email": "resident@example.com",
                "full_name": "Other App Resident",
                "role": "resident",
                "status": "active",
                "unit_label": "X-101",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )
    monkeypatch.setattr(housing_service, "get_collection", lambda name: joins)

    async def fake_get_tenant(tenant_id):
        return {"tenant_id": tenant_id, "status": "active", "app_keys": ["gruhamitra"], "organization_type": "HOUSING"}

    monkeypatch.setattr(housing_service, "get_tenant", fake_get_tenant)

    created = await housing_service.create_public_join_request(
        society_id="society-1",
        payload=PublicJoinRequestCreate(
            full_name="Gruha Resident",
            email="resident@example.com",
            mobile="9999999999",
        ),
    )
    assert joins.find_one_queries[0]["app_key"] == "gruhamitra"
    assert created["app_key"] == "gruhamitra"

    users: list[dict] = []

    async def fake_create_user(**kwargs):
        users.append(kwargs)

    joins.rows.append(
        {
            "id": "m-gruha",
            "society_id": "society-1",
            "app_key": "gruhamitra",
            "email": "resident@example.com",
            "full_name": "Gruha Resident",
            "role": "resident",
            "status": "active",
            "created_at": now,
            "updated_at": now,
        }
    )
    monkeypatch.setattr(housing_service, "create_user", fake_create_user)

    result = await housing_service.complete_resident_registration(
        payload=CompleteResidentRegistrationRequest(
            email="resident@example.com",
            password="Secret-Pass123!",
            terms_accepted=True,
            privacy_accepted=True,
        )
    )

    assert joins.find_one_queries[-1] == {
        "email": "resident@example.com",
        "app_key": "gruhamitra",
        "status": "active",
    }
    assert users[0]["app_key"] == "gruhamitra"
    assert result["society_id"] == "society-1"


@pytest.mark.asyncio
async def test_join_request_profile_and_unit_reads_include_app_key(monkeypatch):
    now = datetime.now(timezone.utc)
    joins = _Collection(
        "housing_membership_requests",
        rows=[
            {
                "id": "m1",
                "society_id": "society-1",
                "app_key": "gruhamitra",
                "email": "resident@example.com",
                "full_name": "Resident",
                "role": "resident",
                "status": "pending",
                "unit_label": "A-101",
                "created_at": now,
                "updated_at": now,
            },
            {
                "id": "m2",
                "society_id": "society-1",
                "app_key": "other-app",
                "email": "resident@example.com",
                "full_name": "Other Resident",
                "role": "resident",
                "status": "pending",
                "unit_label": "X-101",
                "created_at": now,
                "updated_at": now,
            },
        ],
    )
    members = _Collection(
        "housing_members",
        rows=[
            {"tenant_id": "society-1", "app_key": "gruhamitra", "flat_number": "A-101"},
            {"tenant_id": "society-1", "app_key": "other-app", "flat_number": "X-101"},
        ],
    )
    collections = {
        housing_service.JOIN_REQUESTS: joins,
        housing_service.MEMBERS: members,
    }
    monkeypatch.setattr(housing_service, "get_collection", lambda name: collections[name])

    await housing_service.list_join_requests(society_id="society-1", app_key="gruhamitra", status="pending")
    await housing_service.list_my_memberships(email="resident@example.com", app_key="gruhamitra")
    units = await housing_service.list_society_units(society_id="society-1", app_key="gruhamitra")

    assert joins.find_queries[0] == {"society_id": "society-1", "app_key": "gruhamitra", "status": "pending"}
    assert joins.find_queries[1] == {"email": "resident@example.com", "app_key": "gruhamitra"}
    assert members.find_queries[0] == {
        "tenant_id": "society-1",
        "app_key": "gruhamitra",
        "flat_number": {"$exists": True},
    }
    assert joins.find_queries[2] == {
        "society_id": "society-1",
        "app_key": "gruhamitra",
        "unit_label": {"$exists": True},
    }
    assert units == [{"id": "society-1:A-101", "unit_label": "A-101"}]


@pytest.mark.asyncio
async def test_arrears_and_damage_claim_store_money_without_float(monkeypatch):
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "member-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "flat_number": "A-101",
            }
        ],
    )
    arrears = _Collection("housing_personal_arrears")
    claims = _Collection("housing_damage_claims")
    collections = {
        housing_service.MEMBERS: members,
        housing_service.ARREARS: arrears,
        housing_service.DAMAGE_CLAIMS: claims,
    }
    monkeypatch.setattr(housing_service, "get_collection", lambda name: collections[name])

    arrears_doc = await housing_service.transfer_to_arrears(
        tenant_id="society-1",
        app_key="gruhamitra",
        payload=ArrearsTransferRequest(member_id="member-1", amount=Decimal("1234.50")),
    )
    claim_result = await housing_service.raise_damage_claim(
        tenant_id="society-1",
        app_key="gruhamitra",
        payload=DamageClaimCreate(flat_id="A-101", amount=Decimal("99.99"), description="Window damage"),
    )

    assert arrears_doc["original_balance"] == "1234.50"
    assert arrears_doc["current_balance"] == "1234.50"
    assert claims.inserted[0]["amount"] == "99.99"
    assert claim_result["total_amount"] == "99.99"


@pytest.mark.asyncio
async def test_router_branding_occupants_and_member_forms_include_app_key(monkeypatch):
    settings = _Collection(
        "housing_society_settings",
        rows=[{"tenant_id": "society-1", "app_key": "gruhamitra", "society_name": "Gruha Society"}],
    )
    documents = _Collection("housing_documents")
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "tenant-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Tenant",
                "flat_number": "A-101",
                "member_type": "tenant",
                "status": "active",
                "is_primary": True,
                "total_occupants": 3,
            },
            {
                "id": "owner-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Owner",
                "flat_number": "A-101",
                "member_type": "owner",
                "status": "active",
            },
            {
                "id": "other-tenant",
                "tenant_id": "society-1",
                "app_key": "other-app",
                "name": "Other",
                "flat_number": "A-101",
                "member_type": "tenant",
                "status": "active",
                "is_primary": True,
                "total_occupants": 9,
            },
        ],
    )
    collections = {
        "housing_society_settings": settings,
        "housing_documents": documents,
        "housing_members": members,
    }
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])
    monkeypatch.setattr(housing_router, "_build_simple_pdf", lambda *args, **kwargs: b"PDF")

    await housing_router._get_society_branding(tenant_id="society-1", app_key="gruhamitra")
    occupants = await housing_router._flat_occupants_map(tenant_id="society-1", app_key="gruhamitra")
    await housing_router.move_police_verification_form(
        member_id="tenant-1",
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "tenant_admin"},
        x_tenant_id=None,
    )
    await housing_router.move_tenant_id_form(
        member_id="tenant-1",
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "tenant_admin"},
        x_tenant_id=None,
    )

    assert settings.find_one_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra"}
    assert members.find_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra"}
    assert occupants == {"A-101": 3}
    assert members.find_one_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "tenant-1"}
    assert members.find_one_queries[1]["app_key"] == "gruhamitra"
    assert members.find_one_queries[2] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "tenant-1"}


@pytest.mark.asyncio
async def test_message_rooms_are_filtered_by_restricted_flat_audience(monkeypatch):
    rooms = _Collection(
        "housing_message_rooms",
        rows=[
            {
                "id": "general",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "General",
                "type": "general",
                "audience_type": "public",
            },
            {
                "id": "meeting-notices",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Meeting Notices",
                "type": "meeting_notices",
                "audience_type": "public",
            },
            {
                "id": "mc-room",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "MC Members",
                "type": "meeting_notices",
                "audience_type": "flats",
                "allowed_flat_numbers": ["A-101"],
            },
            {
                "id": "other-room",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Other Block",
                "type": "meeting_notices",
                "audience_type": "flats",
                "allowed_flat_numbers": ["B-201"],
            },
        ],
    )
    messages = _Collection("housing_messages")
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "member-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "email": "resident@example.com",
                "flat_number": "A-101",
            }
        ],
    )
    collections = {
        "housing_message_rooms": rooms,
        "housing_messages": messages,
        "housing_members": members,
    }
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    current_user = {
        "tenant_id": "society-1",
        "app_key": "gruhamitra",
        "role": "member",
        "email": "resident@example.com",
        "sub": "member-1",
    }
    visible = await housing_router.messages_list_rooms(current_user=current_user, x_tenant_id=None, x_app_key=None)

    assert {room["id"] for room in visible} == {"general", "meeting-notices", "mc-room"}
    with pytest.raises(Exception) as exc:
        await housing_router.messages_list_for_room(
            room_id="other-room",
            current_user=current_user,
            x_tenant_id=None,
            x_app_key=None,
        )
    assert exc.value.status_code == 404


@pytest.mark.asyncio
async def test_meeting_notice_posts_to_selected_restricted_room(monkeypatch):
    meetings = _Collection(
        "housing_meetings",
        rows=[
            {
                "id": "meeting-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "meeting_title": "MC Meeting",
                "meeting_type": "MC",
                "meeting_date": "2026-04-30",
                "meeting_time": "5:00 PM",
                "venue": "Hall",
                "notice_room_id": "mc-room",
                "agenda_items": [],
            }
        ],
    )
    rooms = _Collection(
        "housing_message_rooms",
        rows=[
            {
                "id": "mc-room",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "MC Members",
                "type": "meeting_notices",
                "audience_type": "flats",
                "allowed_flat_numbers": ["A-101"],
            }
        ],
    )
    messages = _Collection("housing_messages")
    resolutions = _Collection("housing_meeting_resolutions")
    members = _Collection("housing_members", rows=[{"tenant_id": "society-1", "app_key": "gruhamitra", "status": "active"}])
    collections = {
        "housing_meetings": meetings,
        "housing_meeting_resolutions": resolutions,
        "housing_message_rooms": rooms,
        "housing_messages": messages,
        "housing_members": members,
    }
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    result = await housing_router.meetings_send_notice(
        meeting_id="meeting-1",
        payload={},
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "secretary", "sub": "admin-1"},
        x_tenant_id=None,
        x_app_key=None,
    )

    assert result["message_room"]["id"] == "mc-room"
    assert messages.inserted[0]["room_id"] == "mc-room"
    assert meetings.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "meeting-1"}


@pytest.mark.asyncio
async def test_visitors_list_is_limited_to_resident_flat(monkeypatch):
    visitors = _Collection(
        "housing_visitor_entries",
        rows=[
            {
                "id": "visit-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "flat_number": "A-101",
                "visitor_name": "Courier One",
                "visitor_type": "delivery",
                "status": "pending",
                "created_at": "2026-06-17T10:00:00Z",
            },
            {
                "id": "visit-2",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "flat_number": "B-201",
                "visitor_name": "Other Flat Guest",
                "visitor_type": "guest",
                "status": "pending",
                "created_at": "2026-06-17T10:05:00Z",
            },
            {
                "id": "visit-3",
                "tenant_id": "society-2",
                "app_key": "gruhamitra",
                "flat_number": "A-101",
                "visitor_name": "Other Society Guest",
                "visitor_type": "guest",
                "status": "pending",
                "created_at": "2026-06-17T10:10:00Z",
            },
        ],
    )
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "member-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "email": "resident@example.com",
                "flat_number": "A-101",
            }
        ],
    )
    collections = {"housing_visitor_entries": visitors, "housing_members": members}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    rows = await housing_router.visitors_list(
        current_user={
            "tenant_id": "society-1",
            "app_key": "gruhamitra",
            "role": "resident",
            "email": "resident@example.com",
            "sub": "member-1",
        },
        x_tenant_id=None,
        x_app_key=None,
    )

    assert [row["id"] for row in rows] == ["visit-1"]
    assert visitors.find_queries[0]["tenant_id"] == "society-1"
    assert visitors.find_queries[0]["app_key"] == "gruhamitra"
    assert visitors.find_queries[0]["$or"][0] == {"flat_number": {"$in": ["A-101"]}}


@pytest.mark.asyncio
async def test_resident_cannot_create_visitor_for_another_flat(monkeypatch):
    visitors = _Collection("housing_visitor_entries")
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "member-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "email": "resident@example.com",
                "flat_number": "A-101",
            }
        ],
    )
    collections = {"housing_visitor_entries": visitors, "housing_members": members}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    with pytest.raises(HTTPException) as exc_info:
        await housing_router.visitors_create(
            payload={"visitor_name": "Wrong Flat", "flat_number": "B-201", "visitor_type": "guest"},
            current_user={
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "role": "resident",
                "email": "resident@example.com",
                "sub": "member-1",
            },
            x_tenant_id=None,
            x_app_key=None,
        )

    assert exc_info.value.status_code == 403
    assert visitors.inserted == []


@pytest.mark.asyncio
async def test_security_can_create_and_check_in_visitor(monkeypatch):
    visitors = _Collection("housing_visitor_entries")
    members = _Collection("housing_members")
    collections = {"housing_visitor_entries": visitors, "housing_members": members}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    created = await housing_router.visitors_create(
        payload={
            "visitor_name": "Delivery Agent",
            "flat_number": "A-101",
            "visitor_type": "delivery",
            "vendor_name": "QuickKart",
        },
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "security", "sub": "guard-1"},
        x_tenant_id=None,
        x_app_key=None,
    )
    checked_in = await housing_router.visitors_check_in(
        visitor_id=created["id"],
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "security", "sub": "guard-1"},
        x_tenant_id=None,
        x_app_key=None,
    )

    assert created["tenant_id"] == "society-1"
    assert created["app_key"] == "gruhamitra"
    assert created["status"] == "pending"
    assert visitors.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": created["id"]}
    assert checked_in["id"] == created["id"]


@pytest.mark.asyncio
async def test_web_push_subscribe_and_unsubscribe(monkeypatch):
    subs = _Collection("housing_web_push_subscriptions")
    collections = {"housing_web_push_subscriptions": subs}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    # Test Subscribe
    res = await housing_router.web_push_subscribe(
        payload=WebPushSubscribeRequest(
            flat_number="A-101",
            subscription={
                "endpoint": "https://fcm.googleapis.com/fcm/send/123",
                "keys": {"p256dh": "key1", "auth": "key2"}
            }
        ),
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "resident"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert res == {"status": "success"}
    assert subs.update_queries[0] == {
        "tenant_id": "society-1",
        "app_key": "gruhamitra",
        "endpoint": "https://fcm.googleapis.com/fcm/send/123"
    }

    # Test Unsubscribe
    unsub_res = await housing_router.web_push_unsubscribe(
        payload={"endpoint": "https://fcm.googleapis.com/fcm/send/123"},
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "resident"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert unsub_res == {"status": "success"}
    assert subs.delete_queries[0] == {
        "tenant_id": "society-1",
        "app_key": "gruhamitra",
        "endpoint": "https://fcm.googleapis.com/fcm/send/123"
    }


@pytest.mark.asyncio
async def test_staff_registry_crud(monkeypatch):
    staff_col = _Collection("housing_staff_members")
    collections = {"housing_staff_members": staff_col}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    # Create Staff Member
    payload = StaffCreateRequest(
        name="Rajesh Kumar",
        phone_number="9876543210",
        role="Housekeeping",
        flat_number=None,
        vehicle_type="none",
        vehicle_number=None
    )
    created = await housing_router.staff_create(
        payload=payload,
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert created["name"] == "Rajesh Kumar"
    assert created["role"] == "Housekeeping"
    assert created["status"] == "active"

    # Mock database state for reading list
    staff_col.rows = [created]

    # List Staff
    staff_list = await housing_router.staff_list(
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert len(staff_list) == 1
    assert staff_list[0]["id"] == created["id"]

    # Update Staff Member
    update_payload = StaffUpdateRequest(
        name="Rajesh K.",
        role="Maintenance"
    )
    updated = await housing_router.staff_update(
        staff_id=created["id"],
        payload=update_payload,
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert staff_col.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": created["id"]}

    # Delete Staff Member
    deleted = await housing_router.staff_delete(
        staff_id=created["id"],
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert deleted == {"status": "success"}


@pytest.mark.asyncio
async def test_staff_attendance_check_in_out(monkeypatch):
    staff_member = {
        "id": "staff-1",
        "tenant_id": "society-1",
        "app_key": "gruhamitra",
        "name": "Rajesh Kumar",
        "phone_number": "9876543210",
        "role": "Housekeeping",
        "status": "active"
    }
    staff_col = _Collection("housing_staff_members", [staff_member])
    attendance_col = _Collection("housing_staff_attendance")
    collections = {
        "housing_staff_members": staff_col,
        "housing_staff_attendance": attendance_col
    }
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    # Check In
    check_in_res = await housing_router.staff_attendance_check_in(
        staff_id="staff-1",
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "security"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert check_in_res["staff_id"] == "staff-1"
    assert check_in_res["status"] == "inside"
    assert check_in_res["checked_in_at"] is not None

    # Mock check-in record in DB
    attendance_col.rows = [check_in_res]

    # Check Out
    check_out_res = await housing_router.staff_attendance_check_out(
        log_id=check_in_res["id"],
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "security"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert check_out_res["id"] == check_in_res["id"]
    assert attendance_col.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": check_in_res["id"]}


@pytest.mark.asyncio
async def test_visitor_passcode_verification(monkeypatch):
    visitors = _Collection("housing_visitor_entries")
    collections = {"housing_visitor_entries": visitors}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    # 1. Create a guest visitor
    guest = await housing_router.visitors_create(
        payload={
            "visitor_name": "John Doe",
            "flat_number": "A-101",
            "visitor_type": "guest",
        },
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert guest["passcode"] != ""
    assert len(guest["passcode"]) == 6

    # Mock DB state
    visitors.rows = [guest]

    # 2. Verify using passcode
    verified = await housing_router.visitors_verify_pass(
        request=Request({"type": "http", "path": "/visitors/verify-pass", "client": ("127.0.0.1", 1234), "headers": []}),
        payload={"code": guest["passcode"]},
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "security"},
        x_tenant_id=None,
        x_app_key=None,
    )
    assert verified["id"] == guest["id"]
    assert verified["visitor_name"] == "John Doe"


@pytest.mark.asyncio
async def test_facility_catalog_is_tenant_and_app_key_scoped(monkeypatch):
    facilities = _Collection(
        "housing_facilities",
        rows=[
            {
                "id": "fac-other",
                "tenant_id": "society-1",
                "app_key": "other-app",
                "name": "Other Clubhouse",
                "booking_fee": "100.00",
                "deposit_amount": "0.00",
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        ],
    )
    collections = {"housing_facilities": facilities}
    monkeypatch.setattr(housing_service, "get_collection", lambda name: collections[name])

    created = await housing_service.create_facility(
        tenant_id="society-1",
        app_key="gruhamitra",
        payload=FacilityCreateRequest(name="Clubhouse", booking_fee=Decimal("250.00")),
    )
    rows = await housing_service.list_facilities(tenant_id="society-1", app_key="gruhamitra")

    assert created["tenant_id"] == "society-1"
    assert created["app_key"] == "gruhamitra"
    assert facilities.find_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "status": "active"}
    assert [row["id"] for row in rows] == [created["id"]]


@pytest.mark.asyncio
async def test_facility_booking_rejects_overlapping_active_slot(monkeypatch):
    now = datetime.now(timezone.utc)
    start = now.replace(hour=10, minute=0, second=0, microsecond=0)
    end = now.replace(hour=12, minute=0, second=0, microsecond=0)
    facilities = _Collection(
        "housing_facilities",
        rows=[
            {
                "id": "facility-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Community Hall",
                "status": "active",
                "booking_fee": "500.00",
                "deposit_amount": "0.00",
            }
        ],
    )
    bookings = _Collection(
        "housing_facility_bookings",
        rows=[
            {
                "id": "booking-existing",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "facility_id": "facility-1",
                "facility_name": "Community Hall",
                "flat_number": "A-101",
                "start_time": start,
                "end_time": end,
                "status": "approved",
                "amount": "500.00",
                "deposit_amount": "0.00",
                "payment_status": "unpaid",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )
    collections = {"housing_facilities": facilities, "housing_facility_bookings": bookings, "housing_members": _Collection("housing_members")}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    with pytest.raises(HTTPException) as exc_info:
        await housing_router.facility_bookings_create(
            payload=FacilityBookingCreateRequest(
                facility_id="facility-1",
                flat_number="A-102",
                start_time=now.replace(hour=11, minute=0, second=0, microsecond=0),
                end_time=now.replace(hour=13, minute=0, second=0, microsecond=0),
            ),
            current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin", "sub": "admin-1"},
            x_tenant_id=None,
            x_app_key=None,
        )

    assert exc_info.value.status_code == 409
    assert bookings.inserted == []
    assert bookings.find_one_queries[0]["tenant_id"] == "society-1"
    assert bookings.find_one_queries[0]["app_key"] == "gruhamitra"
    assert bookings.find_one_queries[0]["status"] == {"$in": ["pending", "approved"]}


@pytest.mark.asyncio
async def test_resident_facility_booking_is_limited_to_own_flat(monkeypatch):
    now = datetime.now(timezone.utc)
    facilities = _Collection(
        "housing_facilities",
        rows=[
            {
                "id": "facility-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "name": "Party Hall",
                "status": "active",
                "booking_fee": "250.00",
                "deposit_amount": "1000.00",
            }
        ],
    )
    bookings = _Collection("housing_facility_bookings")
    members = _Collection(
        "housing_members",
        rows=[
            {
                "id": "member-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "email": "resident@example.com",
                "flat_number": "A-101",
            }
        ],
    )
    collections = {"housing_facilities": facilities, "housing_facility_bookings": bookings, "housing_members": members}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    with pytest.raises(HTTPException) as exc_info:
        await housing_router.facility_bookings_create(
            payload=FacilityBookingCreateRequest(
                facility_id="facility-1",
                flat_number="B-201",
                start_time=now.replace(hour=14, minute=0, second=0, microsecond=0),
                end_time=now.replace(hour=16, minute=0, second=0, microsecond=0),
            ),
            current_user={
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "role": "resident",
                "email": "resident@example.com",
                "sub": "member-1",
            },
            x_tenant_id=None,
            x_app_key=None,
        )

    assert exc_info.value.status_code == 403
    assert bookings.inserted == []

    created = await housing_router.facility_bookings_create(
        payload=FacilityBookingCreateRequest(
            facility_id="facility-1",
            start_time=now.replace(hour=17, minute=0, second=0, microsecond=0),
            end_time=now.replace(hour=18, minute=0, second=0, microsecond=0),
        ),
        current_user={
            "tenant_id": "society-1",
            "app_key": "gruhamitra",
            "role": "resident",
            "email": "resident@example.com",
            "sub": "member-1",
        },
        x_tenant_id=None,
        x_app_key=None,
    )

    assert created.flat_number == "A-101"
    assert created.status == "pending"
    assert created.payment_status == "unpaid"
    assert bookings.inserted[0]["tenant_id"] == "society-1"
    assert bookings.inserted[0]["app_key"] == "gruhamitra"


@pytest.mark.asyncio
async def test_facility_booking_cancel_keeps_tenant_scope(monkeypatch):
    now = datetime.now(timezone.utc)
    bookings = _Collection(
        "housing_facility_bookings",
        rows=[
            {
                "id": "booking-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "facility_id": "facility-1",
                "facility_name": "Gym",
                "flat_number": "A-101",
                "start_time": now.replace(hour=8, minute=0, second=0, microsecond=0),
                "end_time": now.replace(hour=9, minute=0, second=0, microsecond=0),
                "status": "approved",
                "amount": "0.00",
                "deposit_amount": "0.00",
                "payment_status": "not_required",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )
    collections = {"housing_facility_bookings": bookings, "housing_members": _Collection("housing_members")}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    cancelled = await housing_router.facility_bookings_cancel(
        booking_id="booking-1",
        payload={"reason": "Resident requested"},
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "admin", "sub": "admin-1"},
        x_tenant_id=None,
        x_app_key=None,
    )

    assert bookings.find_one_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "booking-1"}
    assert bookings.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "booking-1"}
    assert cancelled.status == "cancelled"


@pytest.mark.asyncio
async def test_society_admin_can_approve_pending_facility_booking_with_confirmation(monkeypatch):
    now = datetime.now(timezone.utc)
    bookings = _Collection(
        "housing_facility_bookings",
        rows=[
            {
                "id": "booking-1",
                "tenant_id": "society-1",
                "app_key": "gruhamitra",
                "facility_id": "facility-1",
                "facility_name": "Community Hall",
                "flat_number": "A-101",
                "start_time": now.replace(hour=18, minute=0, second=0, microsecond=0),
                "end_time": now.replace(hour=20, minute=0, second=0, microsecond=0),
                "status": "pending",
                "amount": "500.00",
                "deposit_amount": "0.00",
                "payment_status": "unpaid",
                "created_at": now,
                "updated_at": now,
            }
        ],
    )
    collections = {"housing_facility_bookings": bookings}
    monkeypatch.setattr(housing_router, "get_collection", lambda name: collections[name])

    approved = await housing_router.facility_bookings_approve(
        booking_id="booking-1",
        current_user={"tenant_id": "society-1", "app_key": "gruhamitra", "role": "secretary", "sub": "admin-1"},
        x_tenant_id=None,
        x_app_key=None,
    )

    assert approved.status == "approved"
    assert "Community Hall booking confirmed for Flat A-101" in (approved.confirmation_message or "")
    assert bookings.update_queries[0] == {"tenant_id": "society-1", "app_key": "gruhamitra", "id": "booking-1"}
    assert bookings.rows[0]["approved_by"] == "admin-1"


