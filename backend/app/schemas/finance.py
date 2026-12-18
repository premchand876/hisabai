"""Phase 3 finance schemas. Money in/out as Decimal (JSON string)."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Money = Field(ge=0, max_digits=14, decimal_places=2)
PosMoney = Field(gt=0, max_digits=14, decimal_places=2)


def _currency(v: str) -> str:
    v = v.strip().upper()
    if len(v) != 3 or not v.isalpha():
        raise ValueError("currency_code must be a 3-letter code")
    return v


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=320)
    address: str | None = None
    notes: str | None = None


class CustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=320)
    address: str | None = None
    notes: str | None = None
    is_active: bool | None = None


class BalanceOut(BaseModel):
    total_billed: Decimal
    total_collected: Decimal
    outstanding_balance: Decimal
    overdue_amount: Decimal
    currency_code: str = "PKR"


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    phone: str | None
    email: str | None
    address: str | None
    notes: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    balance: BalanceOut | None = None


class InvoiceItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    unit: str | None = Field(default=None, max_length=32)
    unit_price: Decimal = Money
    discount_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    tax_amount: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)


class InvoiceItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    description: str
    quantity: Decimal
    unit: str | None
    unit_price: Decimal
    discount_amount: Decimal
    tax_amount: Decimal
    line_total: Decimal
    sort_order: int


class InvoiceCreate(BaseModel):
    customer_id: uuid.UUID
    invoice_number: str = Field(min_length=1, max_length=64)
    issue_date: date
    due_date: date
    currency_code: str = "PKR"
    items: list[InvoiceItemIn] = Field(min_length=1)
    discount_total: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    tax_total: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    notes: str | None = None
    lifecycle: str = Field(default="draft", pattern="^(draft|issued)$")
    confirm_duplicate: bool = False

    _cur = field_validator("currency_code")(_currency)


class InvoiceUpdate(BaseModel):
    customer_id: uuid.UUID | None = None
    invoice_number: str | None = Field(default=None, min_length=1, max_length=64)
    issue_date: date | None = None
    due_date: date | None = None
    currency_code: str | None = None
    items: list[InvoiceItemIn] | None = Field(default=None, min_length=1)
    discount_total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    tax_total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    notes: str | None = None
    confirm_duplicate: bool = False

    _cur = field_validator("currency_code")(lambda v: _currency(v) if v else v)


class InvoiceOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    document_id: uuid.UUID | None = None
    invoice_number: str
    issue_date: date
    due_date: date
    currency_code: str
    subtotal: Decimal
    discount_total: Decimal
    tax_total: Decimal
    total: Decimal
    lifecycle: str
    status: str
    payment_status: str
    is_overdue: bool
    allocated_amount: Decimal
    outstanding_amount: Decimal
    issued_at: datetime | None
    voided_at: datetime | None
    void_reason: str | None
    notes: str | None
    items: list[InvoiceItemOut]
    created_at: datetime
    updated_at: datetime


class ReasonIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class AllocationIn(BaseModel):
    invoice_id: uuid.UUID
    amount: Decimal = PosMoney


class PaymentCreate(BaseModel):
    customer_id: uuid.UUID
    amount: Decimal = PosMoney
    currency_code: str = "PKR"
    payment_date: date
    method: str = Field(default="cash", max_length=40)
    reference: str | None = Field(default=None, max_length=120)
    notes: str | None = None
    allocations: list[AllocationIn] = Field(default_factory=list)
    idempotency_key: str | None = Field(default=None, max_length=120)

    _cur = field_validator("currency_code")(_currency)


class AllocationsCreate(BaseModel):
    allocations: list[AllocationIn] = Field(min_length=1)


class AllocationOut(BaseModel):
    id: uuid.UUID
    invoice_id: uuid.UUID
    invoice_number: str
    allocated_amount: Decimal


class PaymentOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    amount: Decimal
    currency_code: str
    payment_date: date
    method: str
    reference: str | None
    notes: str | None
    status: str
    allocated_amount: Decimal
    unallocated_amount: Decimal
    allocations: list[AllocationOut]
    reversed_at: datetime | None
    reverse_reason: str | None
    created_at: datetime


class ExpenseCreate(BaseModel):
    category: str = Field(min_length=1, max_length=80)
    vendor: str | None = Field(default=None, max_length=200)
    description: str | None = None
    amount: Decimal = PosMoney
    currency_code: str = "PKR"
    expense_date: date
    payment_method: str | None = Field(default=None, max_length=40)
    status: str = Field(default="recorded", pattern="^(recorded|scheduled|paid)$")

    _cur = field_validator("currency_code")(_currency)


class ExpenseUpdate(BaseModel):
    category: str | None = Field(default=None, min_length=1, max_length=80)
    vendor: str | None = Field(default=None, max_length=200)
    description: str | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency_code: str | None = None
    expense_date: date | None = None
    payment_method: str | None = Field(default=None, max_length=40)
    status: str | None = Field(default=None, pattern="^(recorded|scheduled|paid)$")

    _cur = field_validator("currency_code")(lambda v: _currency(v) if v else v)


class ExpenseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    business_id: uuid.UUID
    category: str
    vendor: str | None
    description: str | None
    amount: Decimal
    currency_code: str
    expense_date: date
    payment_method: str | None
    status: str
    void_reason: str | None
    created_at: datetime
    updated_at: datetime


class Page(BaseModel):
    items: list
    total: int
    limit: int
    offset: int
