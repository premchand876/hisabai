"""Phase 5 document schemas. storage_key/checksum are never exposed."""
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.finance import InvoiceItemIn, InvoiceOut


class DocumentOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    original_name: str
    mime_type: str
    size_bytes: int
    document_type: str
    status: str
    failure_reason: str | None
    invoice_id: uuid.UUID | None = None
    duplicate_warning: bool = False
    duplicate_document_id: uuid.UUID | None = None
    ocr_available: bool = False
    vision_ocr_available: bool = False
    created_at: datetime
    processed_at: datetime | None


class ExtractionOut(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    attempt_number: int
    provider: str
    fields: dict
    line_items: list
    warnings: list
    review_required: bool
    created_at: datetime


class ExtractionPatch(BaseModel):
    """Human corrections: {field_name: value}; line_items replaces items."""
    fields: dict = Field(default_factory=dict)
    line_items: list[InvoiceItemIn] | None = None


class VerifyIn(BaseModel):
    """Human verification payload. Every field is optional and falls back
    to the (possibly corrected) extraction; customer must be chosen
    explicitly: an existing customer_id, or create_customer=true."""
    customer_id: uuid.UUID | None = None
    create_customer: bool = False
    customer_name: str | None = Field(default=None, max_length=200)
    customer_phone: str | None = Field(default=None, max_length=40)
    customer_email: str | None = Field(default=None, max_length=320)
    invoice_number: str | None = Field(default=None, max_length=64)
    issue_date: date | None = None
    due_date: date | None = None
    currency_code: str | None = None
    subtotal: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    discount_total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    tax_total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    total: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    items: list[InvoiceItemIn] | None = None
    lifecycle: str = Field(default="issued", pattern="^(draft|issued)$")
    confirm_duplicate: bool = False
    notes: str | None = None


class VerifyOut(BaseModel):
    document: DocumentOut
    invoice: InvoiceOut
