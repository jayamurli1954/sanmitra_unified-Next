"""Sample data for the GruhaMitra demo society (Settings > Data & Security > Import Demo Data).

Only runs for tenant ids listed in ``GRUHAMITRA_DEMO_TENANT_IDS`` so it can never put
sample entries into a real society's books. Every step goes through the same service
code the app uses, and every step is skip-if-present, so running it again is safe.

What it creates (dates relative to today):
- society profile, billing rules and late-fee rules
- the current financial year (April-March)
- block A: 3 floors x 4 flats = 12 flats (A-101 .. A-304); A-304 is left vacant
- 11 residents with occupant counts
- opening bank balance, plus last month's and this month's society expenses
- last month's maintenance bills, posted; 7 flats paid (one with an advance), 4 due
- 2 open complaints

This month is deliberately left unbilled so "Generate Bills" can be shown live.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.chart import initialize_default_chart_of_accounts
from app.accounting.schemas import JournalLineIn, JournalPostRequest
from app.accounting.service import post_journal_entry
from app.config import get_settings
from app.modules.housing.schemas import MaintenanceCollectionCreateRequest
from app.modules.housing.service import _find_account_id_by_codes, record_maintenance_collection
from app.modules.housing_compat import router as housing_router
from app.modules.housing_compat.schemas import (
    FinancialYearCreateRequest,
    MemberCreateRequest,
    SocietySettingsUpdate,
)
from app.modules.housing_compat.service import (
    create_financial_year,
    create_member,
    list_financial_years,
    list_flats,
    save_society_settings,
)

DEMO_SOURCE = "gruhamitra-demo-seed"
VACANT_FLAT = "A-304"

SOCIETY_PROFILE: dict[str, Any] = {
    "society_name": "GruhaMitra Demo Society",
    "registration_number": "DEMO/HSG/2024/0001",
    "address": "12, Demo Layout, 2nd Cross, Whitefield",
    "city": "Bengaluru",
    "state": "Karnataka",
    "pin_code": "560066",
    "contact_email": "demo.admin@gruhamitra.sanmitratech.in",
    "contact_phone": "+91 80000 00000",
    "financial_year_start": "apr-mar",
    # Billing rules
    "maintenance_calculation_logic": "sqft",
    "maintenance_rate_sqft": 2.5,
    "maintenance_rate_flat": 0,
    "sinking_fund_rate": 300,
    "repair_fund_rate": 200,
    "association_fund_rate": 0,
    "corpus_fund_rate": 0,
    "water_calculation_type": "person",
    "water_rate_per_person": 0,
    "water_min_charge": 0,
    "expense_distribution_logic": "equal",
    # Late fee & penalties
    "bill_due_days": 10,
    "late_payment_grace_days": 5,
    "late_payment_penalty_type": "fixed",
    "late_payment_penalty_value": 100,
    "interest_on_overdue": False,
    "interest_rate": 0,
}

BLOCKS = [{"name": "A", "floors": 3, "flatsPerFloor": 4}]

# (flat, name, member_type, occupants, occupation)
RESIDENTS: list[tuple[str, str, str, int, str]] = [
    ("A-101", "Ramesh Iyer", "owner", 4, "Banker"),
    ("A-102", "Priya Nair", "owner", 3, "Software Engineer"),
    ("A-103", "Suresh Kumar", "tenant", 2, "Teacher"),
    ("A-104", "Anitha Rao", "owner", 5, "Doctor"),
    ("A-201", "Mohammed Irfan", "owner", 4, "Business"),
    ("A-202", "Kavya Hegde", "tenant", 2, "Designer"),
    ("A-203", "Venkatesh Murthy", "owner", 3, "Chartered Accountant"),
    ("A-204", "Deepa Shetty", "owner", 4, "Architect"),
    ("A-301", "Arjun Menon", "tenant", 1, "Consultant"),
    ("A-302", "Lakshmi Prasad", "owner", 3, "Retired"),
    ("A-303", "Rahul Deshpande", "owner", 4, "Engineer"),
]

# Monthly society expenses posted as Dr expense / Cr bank: (code, amount, narration).
MONTHLY_EXPENSES: list[tuple[str, Decimal, str]] = [
    ("52001", Decimal("15000.00"), "Security agency charges"),
    ("53003", Decimal("8000.00"), "Housekeeping contract"),
    ("53004", Decimal("3500.00"), "Lift AMC"),
    ("53007", Decimal("5500.00"), "Water tanker supply"),
]

OPENING_BANK_BALANCE = Decimal("250000.00")

# (flat, extra paid over the bill, payment mode)
PAYMENTS: list[tuple[str, Decimal, str]] = [
    ("A-101", Decimal("0.00"), "upi"),
    ("A-102", Decimal("0.00"), "bank"),
    ("A-104", Decimal("1000.00"), "bank"),  # pays extra -> advance from member
    ("A-201", Decimal("0.00"), "cheque"),
    ("A-203", Decimal("0.00"), "upi"),
    ("A-204", Decimal("0.00"), "cash"),
    ("A-302", Decimal("0.00"), "upi"),
]

COMPLAINTS = [
    ("Lift making noise", "The lift makes a grinding noise between floors 2 and 3.", "maintenance", "high", "A-203"),
    ("Corridor light not working", "Second floor corridor light near A-202 is off since two days.", "electrical", "medium", "A-202"),
]


def is_demo_tenant(tenant_id: str) -> bool:
    return str(tenant_id or "").strip() in set(get_settings().GRUHAMITRA_DEMO_TENANT_IDS)


def _previous_month(today: date) -> tuple[int, int]:
    return (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)


def _day_in_month(year: int, month: int, day: int, today: date) -> date:
    candidate = date(year, month, min(day, calendar.monthrange(year, month)[1]))
    return min(candidate, today)


async def _post_once(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    created_by: str,
    key: str,
    entry_date: date,
    description: str,
    debit_code: str,
    credit_code: str,
    amount: Decimal,
) -> bool:
    debit_id = await _find_account_id_by_codes(session, tenant_id=tenant_id, app_key=app_key, codes=(debit_code,))
    credit_id = await _find_account_id_by_codes(session, tenant_id=tenant_id, app_key=app_key, codes=(credit_code,))
    if not debit_id or not credit_id:
        raise HTTPException(status_code=400, detail=f"Chart of accounts is missing {debit_code} or {credit_code}")
    _entry, created = await post_journal_entry(
        session,
        tenant_id=tenant_id,
        app_key=app_key,
        accounting_entity_id="primary",
        created_by=created_by,
        payload=JournalPostRequest(
            entry_date=entry_date,
            description=description,
            reference=key.rsplit(":", 1)[-1][:120],
            source_module=DEMO_SOURCE,
            lines=[
                JournalLineIn(account_id=debit_id, debit=amount, credit=Decimal("0.00")),
                JournalLineIn(account_id=credit_id, debit=Decimal("0.00"), credit=amount),
            ],
        ),
        idempotency_key=f"gruhamitra:{tenant_id}:{app_key}:{DEMO_SOURCE}:{key}",
    )
    return bool(created)


async def import_demo_society(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    created_by: str,
    today: date | None = None,
) -> dict[str, Any]:
    if not is_demo_tenant(tenant_id):
        raise HTTPException(
            status_code=403,
            detail="Demo data can only be imported into the GruhaMitra demo society, never into a live society.",
        )
    today = today or date.today()
    imported: dict[str, Any] = {}

    # 1. Chart of accounts.
    await initialize_default_chart_of_accounts(
        session, tenant_id=tenant_id, app_key=app_key, accounting_entity_id="primary", organization_type="HOUSING"
    )
    await session.commit()

    # 2. Profile, billing rules, late fees. Blocks are sent only when the society has no
    #    flats yet, because sending blocks regenerates (deletes and recreates) all flats.
    existing_flats = await list_flats(tenant_id=tenant_id, app_key=app_key)
    settings_payload = dict(SOCIETY_PROFILE)
    if not existing_flats:
        settings_payload["blocks_config"] = BLOCKS
    await save_society_settings(tenant_id=tenant_id, app_key=app_key, payload=SocietySettingsUpdate(**settings_payload))

    # 3. Make sure the full 3 x 4 layout exists. A society that already has some flats
    #    keeps them (they may carry bills); only the missing flat numbers are added, and
    #    the stored block layout is updated without regenerating flats.
    flats_col = housing_router.get_collection("housing_flats")
    have = {str(f.get("flat_number") or "").upper() for f in await list_flats(tenant_id=tenant_id, app_key=app_key)}
    now = datetime.now(timezone.utc)
    added_flats = 0
    for floor in range(1, BLOCKS[0]["floors"] + 1):
        for idx in range(1, BLOCKS[0]["flatsPerFloor"] + 1):
            number = f"{BLOCKS[0]['name']}-{floor}{idx:02d}"
            if number in have:
                continue
            await flats_col.insert_one(
                {
                    "id": str(uuid4()),
                    "tenant_id": tenant_id,
                    "app_key": app_key,
                    "flat_number": number,
                    "block": BLOCKS[0]["name"],
                    "floor": floor,
                    "status": "vacant",
                    "area_sqft": None,
                    "bedrooms": None,
                    "parking_slots": None,
                    "created_at": now,
                    "updated_at": now,
                }
            )
            added_flats += 1
    if added_flats and existing_flats:
        await housing_router.get_collection("housing_society_settings").update_one(
            {"tenant_id": tenant_id, "app_key": app_key},
            {"$set": {"blocks_config": [{**BLOCKS[0], "flatsByFloor": None}], "updated_at": now}},
        )

    # 4. Flat sizes and occupancy status.
    flats = await list_flats(tenant_id=tenant_id, app_key=app_key)
    occupied = {flat for flat, *_rest in RESIDENTS}
    for flat in flats:
        number = str(flat.get("flat_number") or "").upper()
        corner = number.endswith("01") or number.endswith("04")
        await flats_col.update_one(
            {"tenant_id": tenant_id, "app_key": app_key, "id": flat.get("id")},
            {
                "$set": {
                    "area_sqft": flat.get("area_sqft") or (1250 if corner else 1050),
                    "bedrooms": flat.get("bedrooms") or (3 if corner else 2),
                    "status": "occupied" if number in occupied else "vacant",
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
    imported["flats"] = len(flats)

    # 4. Financial year (April-March) covering today.
    fy_start_year = today.year if today.month >= 4 else today.year - 1
    year_name = f"FY {fy_start_year}-{str(fy_start_year + 1)[-2:]}"
    years = await list_financial_years(tenant_id=tenant_id, app_key=app_key)
    if not any(str(row.get("year_name")) == year_name for row in years):
        await create_financial_year(
            tenant_id=tenant_id,
            app_key=app_key,
            payload=FinancialYearCreateRequest(
                year_name=year_name,
                start_date=date(fy_start_year, 4, 1),
                end_date=date(fy_start_year + 1, 3, 31),
            ),
        )
        imported["financial_year"] = year_name

    # 5. Residents.
    members_col = housing_router.get_collection("housing_members")
    added_members = 0
    for index, (flat, name, member_type, occupants, occupation) in enumerate(RESIDENTS, start=1):
        taken = await members_col.find_one(
            {"tenant_id": tenant_id, "app_key": app_key, "flat_number": flat, "status": "active"}
        )
        if taken:
            continue
        await create_member(
            tenant_id=tenant_id,
            app_key=app_key,
            payload=MemberCreateRequest(
                name=name,
                phone_number=f"98450{index:05d}",
                email=f"resident.{flat.replace('-', '').lower()}@gruhamitra.sanmitratech.in",
                flat_number=flat,
                member_type=member_type,
                move_in_date=datetime(fy_start_year - 1, 6, 1, tzinfo=timezone.utc),
                total_occupants=occupants,
                occupation=occupation,
            ),
        )
        added_members += 1
    imported["members"] = added_members

    # 6. Opening bank balance and monthly expenses (last month and this month).
    await _post_once(
        session,
        tenant_id=tenant_id,
        app_key=app_key,
        created_by=created_by,
        key="opening-bank",
        entry_date=date(fy_start_year, 4, 1),
        description="Opening bank balance (demo)",
        debit_code="11010",
        credit_code="31099",
        amount=OPENING_BANK_BALANCE,
    )
    prev_year, prev_month = _previous_month(today)
    expenses_posted = 0
    for year, month in ((prev_year, prev_month), (today.year, today.month)):
        when = _day_in_month(year, month, 5, today)
        for code, amount, narration in MONTHLY_EXPENSES:
            created = await _post_once(
                session,
                tenant_id=tenant_id,
                app_key=app_key,
                created_by=created_by,
                key=f"expense-{year}-{month:02d}-{code}",
                entry_date=when,
                description=f"{narration} - {calendar.month_name[month]} {year} (demo)",
                debit_code=code,
                credit_code="11010",
                amount=amount,
            )
            expenses_posted += int(created)
    imported["expense_entries"] = expenses_posted

    # 7. Last month's bills, generated and posted like "Generate Bills" + auto-post.
    bills_col, _ = housing_router._maintenance_collections()
    prev_period = {"tenant_id": tenant_id, "app_key": app_key, "month": prev_month, "year": prev_year}
    already_billed = {
        str(row.get("flat_number") or "").upper()
        for row in await bills_col.find({**prev_period, "status": {"$ne": "reversed"}}).to_list(length=5000)
    }
    if not already_billed.issuperset(occupied):
        # Generate for every occupied flat (so shared charges split the same way), then keep
        # only the flats that were not billed yet. Never touches existing bills.
        result = await housing_router._build_maintenance_bills(
            tenant_id=tenant_id,
            app_key=app_key,
            payload={"month": prev_month, "year": prev_year, "auto_post_to_accounting": True},
            current_user={"sub": created_by},
            session=session,
            replace_existing=not already_billed,
        )
        new_bills = []
        for bill in result.get("bills") or []:
            if str(bill.get("flat_number") or "").upper() in already_billed:
                await bills_col.delete_one({**prev_period, "id": bill.get("id"), "is_posted": False})
            else:
                new_bills.append(bill)
        now_iso = datetime.now(timezone.utc).isoformat()
        for bill in new_bills:
            journal_id = await housing_router._post_maintenance_bill_to_accounting(
                session, tenant_id=tenant_id, app_key=app_key, bill=bill, current_user={"sub": created_by}
            )
            await bills_col.update_one(
                {"tenant_id": tenant_id, "app_key": app_key, "id": bill.get("id")},
                {
                    "$set": {
                        "is_posted": True,
                        "posting_status": "posted",
                        "status": "posted",
                        "journal_entry_id": journal_id,
                        "posted_at": now_iso,
                        "updated_at": now_iso,
                    }
                },
            )
        imported["bills"] = len(new_bills)

    # 8. Payments against last month's bills (7 of 11 flats; one pays extra).
    paid_on = _day_in_month(today.year, today.month, 3, today)
    payments = 0
    for flat, extra, mode in PAYMENTS:
        bill = await bills_col.find_one(
            {"tenant_id": tenant_id, "app_key": app_key, "flat_number": flat, "month": prev_month, "year": prev_year, "is_posted": True}
        )
        if not bill:
            continue
        reference = f"DEMO-{prev_year}{prev_month:02d}-{flat}"
        try:
            await record_maintenance_collection(
                session,
                tenant_id=tenant_id,
                app_key=app_key,
                created_by=created_by,
                payload=MaintenanceCollectionCreateRequest(
                    amount=Decimal(str(bill.get("amount") or 0)) + extra,
                    bill_id=str(bill.get("id")),
                    flat_number=flat,
                    resident_name=next(name for f, name, *_ in RESIDENTS if f == flat),
                    payment_mode=mode,
                    collected_on=paid_on,
                    reference=reference,
                ),
            )
            payments += 1
        except HTTPException as exc:
            if exc.status_code != 409:  # 409 = already recorded on an earlier run
                raise
    imported["payments"] = payments

    # 9. A couple of open complaints for the dashboard and Complaints screen.
    complaints_col = housing_router._complaints_collection()
    added_complaints = 0
    for title, description, kind, priority, flat in COMPLAINTS:
        if await complaints_col.find_one({"tenant_id": tenant_id, "app_key": app_key, "title": title, "source": DEMO_SOURCE}):
            continue
        now = datetime.now(timezone.utc).isoformat()
        await complaints_col.insert_one(
            {
                "id": str(uuid4()),
                "tenant_id": tenant_id,
                "app_key": app_key,
                "title": title,
                "description": description,
                "type": kind,
                "priority": priority,
                "scope": "common",
                "status": "open",
                "user_name": next(name for f, name, *_ in RESIDENTS if f == flat),
                "flat_number": flat,
                "created_by": created_by,
                "created_at": now,
                "updated_at": now,
                "resolved_at": None,
                "source": DEMO_SOURCE,
            }
        )
        added_complaints += 1
    imported["complaints"] = added_complaints

    paid_flats = await bills_col.count_documents({**prev_period, "status": "paid"})
    billed_flats = await bills_col.count_documents({**prev_period, "status": {"$ne": "reversed"}})
    return {
        "status": "ok",
        "tenant_id": tenant_id,
        "imported": imported,
        "billed_period": {"month": prev_month, "year": prev_year},
        "vacant_flat": VACANT_FLAT,
        "message": (
            f"Demo data ready. {calendar.month_name[prev_month]} {prev_year} bills are posted, "
            f"{paid_flats} of {billed_flats} flats paid; {calendar.month_name[today.month]} {today.year} is left for you to bill."
        ),
    }
