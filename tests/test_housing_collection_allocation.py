"""GruhaMitra maintenance collections: payment date, cash vs bank, allocation and advances."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

import app.modules.housing.service as housing_service
from app.modules.housing.schemas import MaintenanceCollectionCreateRequest
from app.modules.housing.service import record_maintenance_collection

ACCOUNTS = {"11001": 1, "11002": 2, "11010": 10, "11011": 11, "12001": 120, "24001": 240}


def _payload(**overrides):
    data = {
        "amount": Decimal("3000.00"),
        "flat_number": "A-101",
        "payment_mode": "bank",
        "collected_on": date(2026, 12, 3),
        "reference": "UTR-1",
    }
    data.update(overrides)
    return MaintenanceCollectionCreateRequest(**data)


def _bill(bill_id, month, amount="3000.00", paid="0.00", status="posted"):
    return {
        "id": bill_id,
        "tenant_id": "T1",
        "app_key": "gruhamitra",
        "flat_number": "A-101",
        "month": month,
        "year": 2026,
        "amount": amount,
        "paid_amount": paid,
        "status": status,
        "is_posted": True,
    }


class _Env:
    """Patches Mongo collections, chart lookup and journal posting for one call."""

    def __init__(self, *, selected=None, open_bills=(), chart=ACCOUNTS, created=True, update_side_effect=None):
        self.collections = AsyncMock()
        self.collections.find_one = AsyncMock(return_value=None)
        self.collections.insert_one = AsyncMock()
        self.collections.delete_one = AsyncMock()
        self.bills = AsyncMock()
        self.bills.find_one = AsyncMock(return_value=selected)
        self.bills.update_one = AsyncMock(
            return_value=MagicMock(matched_count=1), side_effect=update_side_effect
        )
        self.open_bills = list(open_bills)
        self.chart = chart
        self.journal = AsyncMock(return_value=(MagicMock(id=900), created))
        self.reverse = AsyncMock(return_value=(MagicMock(id=901), True))
        self.open_calls: list[dict] = []

    async def _open(self, **kwargs):
        self.open_calls.append(kwargs)
        return self.open_bills

    async def _find(self, _session, *, codes, required=True, **_kwargs):
        for code in codes:
            if code in self.chart:
                return self.chart[code], code
        if not required:
            return None
        raise HTTPException(status_code=422, detail="missing account")

    async def run(self, payload):
        def get_collection(name):
            return self.bills if name == "housing_maintenance_bills" else self.collections

        with patch.object(housing_service, "get_collection", side_effect=get_collection), \
             patch.object(housing_service, "_open_bills_for_flat", side_effect=self._open), \
             patch.object(housing_service, "_find_account_by_codes", side_effect=self._find), \
             patch.object(housing_service, "post_journal_entry", self.journal), \
             patch.object(housing_service, "reverse_journal_entry", self.reverse):
            return await record_maintenance_collection(
                AsyncMock(spec=AsyncSession),
                tenant_id="T1",
                app_key="gruhamitra",
                created_by="admin",
                payload=payload,
            )

    def journal_lines(self):
        lines = self.journal.call_args.kwargs["payload"].lines
        return [(line.account_id, line.debit, line.credit) for line in lines]


# ── 1. payment date ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_journal_is_dated_on_the_payment_date_not_today():
    env = _Env(selected=_bill("b-dec", 12))
    await env.run(_payload(bill_id="b-dec", collected_on=date(2026, 12, 3)))
    assert env.journal.call_args.kwargs["payload"].entry_date == date(2026, 12, 3)
    assert env.collections.insert_one.call_args[0][0]["collected_on"] == "2026-12-03"


def test_future_payment_date_is_rejected():
    with pytest.raises(ValidationError, match="future"):
        _payload(collected_on=date.today() + timedelta(days=5))


# ── 2. cash vs bank ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cash_payment_debits_cash_in_hand():
    env = _Env(selected=_bill("b-dec", 12))
    result = await env.run(_payload(bill_id="b-dec", payment_mode="cash"))
    assert result["debit_account_code"] == "11001"
    assert env.journal_lines()[0] == (1, Decimal("3000.00"), Decimal("0"))


@pytest.mark.asyncio
async def test_upi_payment_debits_bank_even_when_cash_account_exists():
    env = _Env(selected=_bill("b-dec", 12))
    result = await env.run(_payload(bill_id="b-dec", payment_mode="upi"))
    assert result["debit_account_code"] == "11010"
    assert env.journal_lines()[0] == (10, Decimal("3000.00"), Decimal("0"))


@pytest.mark.asyncio
async def test_find_account_by_codes_respects_preference_order_not_code_order():
    session = AsyncMock(spec=AsyncSession)
    result = MagicMock()
    result.all.return_value = [(1, "11001"), (10, "11010")]
    session.execute = AsyncMock(return_value=result)
    found = await housing_service._find_account_by_codes(
        session, tenant_id="T1", app_key="gruhamitra", codes=housing_service.DEFAULT_BANK_ACCOUNT_CODES
    )
    assert found == (10, "11010")


# ── 3. payment without a bill ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_payment_without_bill_settles_open_bills_oldest_first():
    env = _Env(open_bills=[_bill("b-oct", 10, paid="1000.00"), _bill("b-nov", 11)])
    result = await env.run(_payload(amount=Decimal("3500.00")))

    assert [(row["bill_id"], row["amount"], row["bill_status"]) for row in result["allocations"]] == [
        ("b-oct", Decimal("2000.00"), "paid"),
        ("b-nov", Decimal("1500.00"), "partially_paid"),
    ]
    assert result["advance_amount"] == Decimal("0.00")
    assert env.journal_lines() == [
        (10, Decimal("3500.00"), Decimal("0")),
        (120, Decimal("0"), Decimal("3500.00")),
    ]
    assert env.bills.update_one.call_count == 2


@pytest.mark.asyncio
async def test_payment_without_bill_and_nothing_due_is_advance_not_income():
    env = _Env(open_bills=[])
    result = await env.run(_payload(amount=Decimal("6000.00")))
    assert result["allocations"] == []
    assert result["advance_amount"] == Decimal("6000.00")
    assert env.journal_lines()[1] == (240, Decimal("0"), Decimal("6000.00"))
    assert not env.bills.update_one.called


@pytest.mark.asyncio
async def test_advance_falls_back_to_member_dues_when_chart_lacks_24001():
    chart = {key: value for key, value in ACCOUNTS.items() if key != "24001"}
    env = _Env(open_bills=[], chart=chart)
    await env.run(_payload(amount=Decimal("500.00")))
    assert env.journal_lines()[1] == (120, Decimal("0"), Decimal("500.00"))


# ── 4. overpayment / split across months ───────────────────────────────────

@pytest.mark.asyncio
async def test_selected_bill_first_then_older_bills_then_advance():
    env = _Env(selected=_bill("b-dec", 12), open_bills=[_bill("b-oct", 10)])
    result = await env.run(_payload(bill_id="b-dec", amount=Decimal("7000.00")))

    assert [row["bill_id"] for row in result["allocations"]] == ["b-dec", "b-oct"]
    assert result["bill_status"] == "paid"
    assert result["advance_amount"] == Decimal("1000.00")
    assert env.open_calls[0]["exclude_bill_id"] == "b-dec"
    assert env.journal_lines() == [
        (10, Decimal("7000.00"), Decimal("0")),
        (120, Decimal("0"), Decimal("6000.00")),
        (240, Decimal("0"), Decimal("1000.00")),
    ]
    doc = env.collections.insert_one.call_args[0][0]
    assert doc["advance_amount"] == "1000.00"
    assert [row["bill_id"] for row in doc["allocations"]] == ["b-dec", "b-oct"]


@pytest.mark.asyncio
async def test_exact_payment_does_not_look_up_other_bills():
    env = _Env(selected=_bill("b-dec", 12))
    await env.run(_payload(bill_id="b-dec", amount=Decimal("3000.00")))
    assert env.open_calls == []


@pytest.mark.asyncio
async def test_failed_second_bill_update_restores_first_and_reverses_journal():
    env = _Env(
        selected=_bill("b-dec", 12),
        open_bills=[_bill("b-oct", 10)],
        update_side_effect=[MagicMock(matched_count=1), RuntimeError("mongo down"), MagicMock(matched_count=1)],
    )
    with pytest.raises(HTTPException) as exc:
        await env.run(_payload(bill_id="b-dec", amount=Decimal("6000.00")))

    assert exc.value.status_code == 500
    restore = env.bills.update_one.call_args_list[2][0]
    assert restore[0]["id"] == "b-dec"
    assert restore[1]["$set"]["status"] == "posted"
    assert env.reverse.await_args.kwargs["journal_id"] == 900
    assert env.collections.delete_one.called


# ── duplicates ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_same_reference_for_same_flat_is_rejected_before_posting():
    env = _Env(selected=_bill("b-dec", 12))
    env.collections.find_one = AsyncMock(return_value={"collection_id": "old"})
    with pytest.raises(HTTPException) as exc:
        await env.run(_payload(bill_id="b-dec"))
    assert exc.value.status_code == 409
    assert not env.collections.insert_one.called
    assert not env.journal.called


@pytest.mark.asyncio
async def test_replayed_journal_is_not_applied_to_bills_twice():
    env = _Env(selected=_bill("b-dec", 12), created=False)
    with pytest.raises(HTTPException) as exc:
        await env.run(_payload(bill_id="b-dec"))
    assert exc.value.status_code == 409
    assert env.collections.delete_one.called
    assert not env.bills.update_one.called
