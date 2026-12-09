from datetime import datetime, timezone
from decimal import Decimal
import logging
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounting.models import Account
from app.accounting.schemas import JournalLineIn, JournalPostRequest
from app.accounting.service import post_journal_entry, reverse_journal_entry
from app.db.mongo import get_collection
from app.modules.housing.schemas import MaintenanceCollectionCreateRequest

MAINTENANCE_COLLECTIONS = "housing_maintenance_collections"
MAINTENANCE_BILLS = "housing_maintenance_bills"
MONEY_QUANT = Decimal("0.01")
# Debit side of a receipt: bank modes prefer the bank account, cash goes to Cash in Hand.
# Codes are tried in the order listed (first one the tenant's chart has wins).
DEFAULT_BANK_ACCOUNT_CODES = ("11010", "11011", "11001")
CASH_ACCOUNT_CODES = ("11001", "11002")
CASH_PAYMENT_MODES = {"cash"}
DEFAULT_MEMBER_DUES_ACCOUNT_CODE = "12001"
# Money received beyond what the flat owes is a liability to the member, not income.
ADVANCE_FROM_MEMBERS_ACCOUNT_CODE = "24001"
OPEN_BILL_EXCLUDED_STATUSES = {"reversed", "paid", "cancelled"}
_logger = logging.getLogger(__name__)


def _money(value: Decimal | str | int) -> Decimal:
    return Decimal(str(value)).quantize(MONEY_QUANT)


def _bill_paid_amount(row: dict) -> Decimal:
    status = str(row.get("status") or row.get("payment_status") or "").strip().lower()
    if status in {"paid", "collected", "settled"}:
        return _money(row.get("amount") or 0)
    return _money(row.get("paid_amount") or row.get("amount_paid") or row.get("collected_amount") or 0)


async def _find_account_by_codes(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    codes: tuple[str, ...],
    required: bool = True,
) -> tuple[int, str] | None:
    """Return (account_id, code) for the first code in ``codes`` the tenant's chart has."""
    result = await session.execute(
        select(Account.id, Account.code).where(
            Account.tenant_id == tenant_id,
            Account.app_key == app_key,
            Account.accounting_entity_id == "primary",
            Account.code.in_(codes),
        )
    )
    found = {str(code): int(account_id) for account_id, code in result.all()}
    for code in codes:
        if code in found:
            return found[code], code
    if not required:
        return None
    raise HTTPException(
        status_code=422,
        detail=f"Required GruhaMitra accounting account not found: one of {', '.join(codes)}",
    )


async def _find_account_id_by_codes(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    codes: tuple[str, ...],
) -> int:
    found = await _find_account_by_codes(session, tenant_id=tenant_id, app_key=app_key, codes=codes)
    return found[0]


def _bill_outstanding(bill: dict) -> Decimal:
    return max(_money(bill.get("amount") or 0) - _bill_paid_amount(bill), Decimal("0.00"))


def _bill_period_key(bill: dict) -> tuple[int, int]:
    try:
        return int(bill.get("year") or 0), int(bill.get("month") or 0)
    except (TypeError, ValueError):
        return 0, 0


async def _open_bills_for_flat(*, tenant_id: str, app_key: str, flat_number: str, exclude_bill_id: str | None) -> list[dict]:
    """Posted, unpaid bills of one flat, oldest period first (where excess money is applied)."""
    flat = str(flat_number or "").strip()
    if not flat:
        return []
    bills = get_collection(MAINTENANCE_BILLS)
    cursor = bills.find(
        {
            "tenant_id": tenant_id,
            "app_key": app_key,
            "flat_number": {"$regex": f"^{re.escape(flat)}$", "$options": "i"},
            "is_posted": True,
        }
    )
    rows = await cursor.to_list(length=500)
    open_rows = [
        row
        for row in rows
        if str(row.get("id") or "") != str(exclude_bill_id or "")
        and str(row.get("status") or "").strip().lower() not in OPEN_BILL_EXCLUDED_STATUSES
        and _bill_outstanding(row) > Decimal("0.00")
    ]
    open_rows.sort(key=_bill_period_key)
    return open_rows


def _allocate(amount: Decimal, bills: list[dict]) -> tuple[list[dict], Decimal]:
    """Apply ``amount`` across ``bills`` in order. Returns (allocations, unapplied remainder)."""
    remaining = amount
    allocations: list[dict] = []
    for bill in bills:
        if remaining <= Decimal("0.00"):
            break
        outstanding = _bill_outstanding(bill)
        if outstanding <= Decimal("0.00"):
            continue
        applied = min(outstanding, remaining)
        paid_after = (_bill_paid_amount(bill) + applied).quantize(MONEY_QUANT)
        outstanding_after = max(_money(bill.get("amount") or 0) - paid_after, Decimal("0.00")).quantize(MONEY_QUANT)
        allocations.append(
            {
                "bill": bill,
                "bill_id": str(bill.get("id")),
                "month": bill.get("month"),
                "year": bill.get("year"),
                "amount": applied.quantize(MONEY_QUANT),
                "paid_amount": paid_after,
                "outstanding_amount": outstanding_after,
                "bill_status": "paid" if outstanding_after == Decimal("0.00") else "partially_paid",
            }
        )
        remaining = (remaining - applied).quantize(MONEY_QUANT)
    return allocations, remaining


async def ensure_maintenance_indexes() -> None:
    collections = get_collection(MAINTENANCE_COLLECTIONS)
    await collections.create_index([("tenant_id", 1), ("app_key", 1), ("collected_on", -1)])
    await collections.create_index([("tenant_id", 1), ("app_key", 1), ("collection_id", 1)], unique=True)


async def record_maintenance_collection(
    session: AsyncSession,
    *,
    tenant_id: str,
    app_key: str,
    created_by: str,
    payload: MaintenanceCollectionCreateRequest,
):
    """Record money received from a flat and post it to the books.

    Dr Cash/Bank (by payment mode) / Cr Member Dues for what settles bills, and
    Cr Advance from Members for any remainder. The selected bill is settled first,
    then the flat's other posted unpaid bills oldest-first. A caller that passes
    ``maintenance_income_account_id`` without a bill keeps the old behaviour of
    crediting that account directly (no bill allocation).
    """
    collections = get_collection(MAINTENANCE_COLLECTIONS)
    bills = get_collection(MAINTENANCE_BILLS)

    collection_id = str(uuid4())
    amount = _money(payload.amount)
    now = datetime.now(timezone.utc)
    bill_id = str(payload.bill_id or "").strip() or None
    reference = str(payload.reference or "").strip() or None
    payment_mode = str(payload.payment_mode or "bank").strip().lower()
    flat_number = str(payload.flat_number or "").strip()

    if reference:
        duplicate = await collections.find_one(
            {"tenant_id": tenant_id, "app_key": app_key, "flat_number": payload.flat_number, "reference": payload.reference}
        )
        if isinstance(duplicate, dict):
            raise HTTPException(
                status_code=409,
                detail=f"A payment with reference {reference} is already recorded for flat {flat_number}",
            )

    selected_bill: dict | None = None
    if bill_id:
        selected_bill = await bills.find_one({"tenant_id": tenant_id, "app_key": app_key, "id": bill_id})
        if not selected_bill:
            raise HTTPException(status_code=404, detail="Maintenance bill not found")
        if str(selected_bill.get("status") or "").strip().lower() == "reversed":
            raise HTTPException(status_code=400, detail="Cannot collect payment for a reversed bill")
        bill_flat = str(selected_bill.get("flat_number") or "").strip().upper()
        if bill_flat and flat_number and bill_flat != flat_number.upper():
            raise HTTPException(status_code=400, detail="Payment flat number does not match the selected bill")
        if _bill_outstanding(selected_bill) <= Decimal("0.00"):
            raise HTTPException(status_code=400, detail="Maintenance bill is already paid")

    legacy_direct_credit = bill_id is None and payload.maintenance_income_account_id is not None
    allocations: list[dict] = []
    advance_amount = Decimal("0.00")
    if not legacy_direct_credit:
        candidates = [selected_bill] if selected_bill else []
        allocations, advance_amount = _allocate(amount, candidates)
        if advance_amount > Decimal("0.00"):
            others = await _open_bills_for_flat(
                tenant_id=tenant_id, app_key=app_key, flat_number=flat_number, exclude_bill_id=bill_id
            )
            more, advance_amount = _allocate(advance_amount, others)
            allocations.extend(more)
    allocated_total = sum((row["amount"] for row in allocations), Decimal("0.00"))

    debit_account_code: str | None = None
    bank_account_id = payload.bank_account_id
    if bank_account_id is None:
        codes = CASH_ACCOUNT_CODES if payment_mode in CASH_PAYMENT_MODES else DEFAULT_BANK_ACCOUNT_CODES
        bank_account_id, debit_account_code = await _find_account_by_codes(
            session, tenant_id=tenant_id, app_key=app_key, codes=codes
        )

    credit_lines: list[JournalLineIn] = []
    if legacy_direct_credit:
        credit_lines.append(JournalLineIn(account_id=payload.maintenance_income_account_id, debit=Decimal("0"), credit=amount))
    else:
        if allocated_total > Decimal("0.00"):
            dues_account_id = payload.maintenance_income_account_id
            if dues_account_id is None:
                dues_account_id = await _find_account_id_by_codes(
                    session, tenant_id=tenant_id, app_key=app_key, codes=(DEFAULT_MEMBER_DUES_ACCOUNT_CODE,)
                )
            credit_lines.append(JournalLineIn(account_id=dues_account_id, debit=Decimal("0"), credit=allocated_total))
        if advance_amount > Decimal("0.00"):
            # Older charts may lack 24001; then the advance sits as a credit on Member Dues.
            advance = await _find_account_by_codes(
                session,
                tenant_id=tenant_id,
                app_key=app_key,
                codes=(ADVANCE_FROM_MEMBERS_ACCOUNT_CODE, DEFAULT_MEMBER_DUES_ACCOUNT_CODE),
            )
            credit_lines.append(JournalLineIn(account_id=advance[0], debit=Decimal("0"), credit=advance_amount))

    doc = {
        "collection_id": collection_id,
        "tenant_id": tenant_id,
        "app_key": app_key,
        "bill_id": bill_id,
        "amount": str(amount),
        "flat_number": payload.flat_number,
        "resident_name": payload.resident_name,
        "payment_mode": payload.payment_mode,
        "collected_on": payload.collected_on.isoformat(),
        "reference": payload.reference,
        "allocations": [
            {"bill_id": row["bill_id"], "month": row["month"], "year": row["year"], "amount": str(row["amount"])}
            for row in allocations
        ],
        "advance_amount": str(advance_amount),
        "created_by": created_by,
        "created_at": now,
    }

    await collections.insert_one(doc)

    try:
        journal_payload = JournalPostRequest(
            entry_date=payload.collected_on,
            description=f"Maintenance collection {collection_id} for flat {payload.flat_number}",
            reference=payload.reference or collection_id,
            lines=[JournalLineIn(account_id=bank_account_id, debit=amount, credit=Decimal("0")), *credit_lines],
        )
        journal_entry, created = await post_journal_entry(
            session,
            app_key=app_key,
            tenant_id=tenant_id,
            accounting_entity_id="primary",
            created_by=created_by,
            payload=journal_payload,
            idempotency_key=(
                f"maintenance-bill:{tenant_id}:{app_key}:{bill_id}:{payload.reference}"
                if bill_id and payload.reference
                else f"maintenance:{collection_id}"
            ),
        )
    except Exception:
        # Compensating rollback for cross-DB write failure.
        await collections.delete_one({"collection_id": collection_id, "tenant_id": tenant_id, "app_key": app_key})
        raise

    if created is False:
        # Same bill + reference already has a journal: this is a resubmission, not new money.
        await collections.delete_one({"collection_id": collection_id, "tenant_id": tenant_id, "app_key": app_key})
        raise HTTPException(
            status_code=409,
            detail=f"A payment with reference {reference} is already recorded for this bill",
        )

    async def _compensate_after_posted_journal(failed_step: str, updated: list[dict]) -> None:
        for row in updated:
            original = row["bill"]
            try:
                await bills.update_one(
                    {"tenant_id": tenant_id, "app_key": app_key, "id": row["bill_id"]},
                    {
                        "$set": {
                            "paid_amount": original.get("paid_amount"),
                            "outstanding_amount": original.get("outstanding_amount"),
                            "status": original.get("status"),
                            "payment_status": original.get("payment_status"),
                            "updated_at": now,
                        },
                        "$pull": {"collection_ids": collection_id, "collection_journal_entry_ids": journal_entry.id},
                    },
                )
            except Exception:
                _logger.exception("Could not restore bill %s after failed collection %s", row["bill_id"], collection_id)
        await collections.delete_one(
            {"collection_id": collection_id, "tenant_id": tenant_id, "app_key": app_key}
        )
        try:
            await reverse_journal_entry(
                session,
                tenant_id=tenant_id,
                journal_id=int(journal_entry.id),
                app_key=app_key,
                accounting_entity_id="primary",
                created_by=created_by,
                reason=f"Compensation after maintenance {failed_step} failure for {collection_id}",
                idempotency_key=f"maintenance-compensate:{collection_id}:{journal_entry.id}",
            )
        except Exception as reversal_exc:
            _logger.exception(
                "Maintenance compensation reversal failed for collection %s",
                collection_id,
            )
            raise HTTPException(
                status_code=500,
                detail=(
                    "Maintenance persistence failed after journal posting, and automatic "
                    "reversal also failed"
                ),
            ) from reversal_exc

    updated: list[dict] = []
    for row in allocations:
        try:
            update_result = await bills.update_one(
                {"tenant_id": tenant_id, "app_key": app_key, "id": row["bill_id"]},
                {
                    "$set": {
                        "paid_amount": str(row["paid_amount"]),
                        "outstanding_amount": str(row["outstanding_amount"]),
                        "status": row["bill_status"],
                        "payment_status": row["bill_status"],
                        "last_collection_id": collection_id,
                        "last_collection_journal_entry_id": journal_entry.id,
                        "last_paid_at": now,
                        "updated_at": now,
                    },
                    "$push": {
                        "collection_ids": collection_id,
                        "collection_journal_entry_ids": journal_entry.id,
                    },
                },
            )
            if update_result.matched_count == 0:
                raise HTTPException(status_code=404, detail="Maintenance bill not found after accounting post")
            updated.append(row)
        except Exception as exc:
            await _compensate_after_posted_journal("bill update", updated)
            raise HTTPException(
                status_code=500,
                detail=(
                    "Maintenance bill update failed after journal posting; "
                    "the accounting entry was automatically reversed"
                ),
            ) from exc

    selected = next((row for row in allocations if row["bill_id"] == bill_id), None)
    return {
        "collection_id": collection_id,
        "tenant_id": tenant_id,
        "amount": payload.amount,
        "journal_entry_id": journal_entry.id,
        "created": created,
        "bill_id": bill_id,
        "bill_status": selected["bill_status"] if selected else None,
        "paid_amount": selected["paid_amount"] if selected else None,
        "outstanding_amount": selected["outstanding_amount"] if selected else None,
        "debit_account_code": debit_account_code,
        "allocations": [
            {
                "bill_id": row["bill_id"],
                "month": row["month"],
                "year": row["year"],
                "amount": row["amount"],
                "bill_status": row["bill_status"],
                "outstanding_amount": row["outstanding_amount"],
            }
            for row in allocations
        ],
        "advance_amount": advance_amount,
    }
