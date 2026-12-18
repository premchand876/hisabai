"""Phase 5 document models. Files live in private storage; storage_key is
never exposed through the API. Extraction is a draft until a human verifies
it into an invoice — extraction alone never creates a financial record."""
import uuid
from datetime import datetime

from sqlalchemy import (Boolean, DateTime, ForeignKey, Index, Integer, JSON,
                        String, Text, UniqueConstraint, Uuid)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin

JSONType = JSON().with_variant(JSONB(), "postgresql")

DOCUMENT_STATUSES = ("uploaded", "queued", "processing", "needs_review",
                     "verified", "rejected", "failed")


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index("ix_documents_business_status", "business_id", "status"),
        Index("ix_documents_business_checksum", "business_id", "checksum"),
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    original_name: Mapped[str] = mapped_column(String(300), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), default="invoice", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="uploaded", nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    extractions: Mapped[list["DocumentExtraction"]] = relationship(
        back_populates="document", cascade="all, delete-orphan",
        order_by="DocumentExtraction.attempt_number")


class DocumentExtraction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_extractions"
    __table_args__ = (
        UniqueConstraint("document_id", "attempt_number",
                         name="uq_extraction_document_attempt"),
        Index("ix_extractions_business", "business_id"),
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("businesses.id", ondelete="CASCADE"), index=True, nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(60), nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extracted_json: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    warnings: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    review_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    document: Mapped[Document] = relationship(back_populates="extractions")
