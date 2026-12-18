"""Phase 7 approval/reminder schemas."""
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ReminderDraftIn(BaseModel):
    invoice_id: uuid.UUID
    language: str = "en"
    channel: str = "test"
    recipient: str | None = Field(default=None, max_length=320)
    message_text: str | None = None
    idempotency_key: str | None = Field(default=None, max_length=120)


class ReminderUpdateIn(BaseModel):
    message_text: str | None = None
    recipient: str | None = Field(default=None, max_length=320)
    language: str | None = None
    channel: str | None = None


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    business_id: uuid.UUID
    customer_id: uuid.UUID
    invoice_id: uuid.UUID
    customer_name: str = ""
    invoice_number: str = ""
    outstanding_amount: Decimal | None = None
    currency_code: str = "PKR"
    language: str
    channel: str
    recipient: str | None
    message_text: str
    status: str
    provider: str | None
    provider_message_id: str | None
    simulated: bool
    delivery_label: str = ""
    failure_reason: str | None
    approval_id: uuid.UUID | None = None
    approval_status: str | None = None
    created_by: uuid.UUID | None
    approved_by: uuid.UUID | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ApprovalDecisionIn(BaseModel):
    note: str | None = None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    business_id: uuid.UUID
    action_type: str
    target_type: str
    target_id: uuid.UUID | None
    proposed_payload: dict
    status: str
    requested_by: uuid.UUID | None
    decided_by: uuid.UUID | None
    decision_note: str | None
    expires_at: datetime | None
    decided_at: datetime | None
    executed_at: datetime | None
    execution_result: dict
    reminder: ReminderOut | None = None
    created_at: datetime
    updated_at: datetime
