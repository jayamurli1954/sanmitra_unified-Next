from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class MaintenanceCollectionCreateRequest(BaseModel):
    amount: Decimal = Field(gt=0)
    bill_id: str | None = Field(default=None, min_length=1, max_length=120)
    flat_number: str = Field(min_length=1, max_length=30)
    resident_name: str | None = Field(default=None, max_length=120)
    payment_mode: str = Field(default="bank", min_length=2, max_length=40)
    collected_on: date
    reference: str | None = Field(default=None, max_length=120)

    bank_account_id: int | None = None
    maintenance_income_account_id: int | None = None

    @field_validator("amount")
    @classmethod
    def normalize_amount(cls, value: Decimal) -> Decimal:
        return value.quantize(Decimal("0.01"))

    @field_validator("collected_on")
    @classmethod
    def not_in_future(cls, value: date) -> date:
        # One day of slack so an IST-morning entry is not rejected by a UTC server clock.
        if value > date.today() + timedelta(days=1):
            raise ValueError("Payment date cannot be in the future")
        return value


class MaintenanceCollectionAllocation(BaseModel):
    bill_id: str
    month: int | None = None
    year: int | None = None
    amount: Decimal
    bill_status: str
    outstanding_amount: Decimal


class MaintenanceCollectionCreateResponse(BaseModel):
    collection_id: str
    tenant_id: str
    amount: Decimal
    journal_entry_id: int
    created: bool
    bill_id: str | None = None
    bill_status: str | None = None
    paid_amount: Decimal | None = None
    outstanding_amount: Decimal | None = None
    debit_account_code: str | None = None
    allocations: list["MaintenanceCollectionAllocation"] = Field(default_factory=list)
    advance_amount: Decimal = Decimal("0.00")
