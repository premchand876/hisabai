"""Phase 7 approvals / reminders / notification outbox models.

A reminder is NEVER sent from draft: it starts pending_approval with a
matching pending Approval. Approving revalidates the invoice at send time
and executes through a notification adapter. The default test adapter
records simulated=true — it is not real delivery.
"""
import uuid
from datetime import datetime

from sqlalchemy import (Boolean, DateTime, ForeignKey, Index, Integer, JSON,
                        String, Text, UniqueConstraint, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

JSONType = JSON().with_variant(JSONB(), "postgresql")


class Reminder(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key",
                         name="uq_reminder_business_idempotency"),
        Index("ix_reminders_business_status", "business_id", "status"),
        Index("ix_reminders_business_invoice", "business_id", "invoice_id"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True, nullable=False)
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("invoices.id", ondelete="RESTRICT"), index=True, nullable=False)
    language: Mapped[str] = mapped_column(String(16), default="en", nullable=False)  # en|ur|ur-roman
    channel: Mapped[str] = mapped_column(String(20), default="test", nullable=False)  # test|email|whatsapp
    recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    # draft|pending_approval|approved|rejected|sending|sent|failed
    status: Mapped[str] = mapped_column(String(24), default="pending_approval", nullable=False)
    provider: Mapped[str | None] = mapped_column(String(40), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Approval(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "approvals"
    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key",
                         name="uq_approval_business_idempotency"),
        Index("ix_approvals_business_status", "business_id", "status"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    action_type: Mapped[str] = mapped_column(String(40), nullable=False)  # send_reminder|record_payment
    target_type: Mapped[str] = mapped_column(String(40), nullable=False)  # reminder|customer
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True, nullable=True)
    proposed_payload: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    # pending|approved|rejected|cancelled|executed|failed
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    execution_result: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(120), nullable=True)


class NotificationOutbox(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        Index("ix_outbox_business_status", "business_id", "status"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    reminder_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reminders.id", ondelete="CASCADE"), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), default="test", nullable=False)
    recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    payload: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="queued", nullable=False)  # queued|sent|failed
    provider_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
