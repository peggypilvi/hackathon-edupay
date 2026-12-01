from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", name="uq_documents_user_hash"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(80))
    storage_ref: Mapped[str] = mapped_column(String(80))
    extraction_status: Mapped[str] = mapped_column(String(24), default="pending_review")
    content_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Extraction(Base):
    __tablename__ = "document_extractions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    proposed_obligations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    deductions: Mapped[list[dict]] = mapped_column(JSON, default=list)
    incomes: Mapped[list[dict]] = mapped_column(JSON, default=list)
    excluded: Mapped[list[dict]] = mapped_column(JSON, default=list)
    evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)
    validation_errors: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(24), default="pending_review")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    event_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    event_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_obligation_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confirmed_deduction_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confirmed_income_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PaymentObligation(Base):
    __tablename__ = "payment_obligations"
    __table_args__ = (
        CheckConstraint("gross_amount > 0", name="ck_obligation_gross_positive"),
        UniqueConstraint("user_id", "source_key", name="uq_obligation_source_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    payee: Mapped[str | None] = mapped_column(String(200), nullable=True)
    currency: Mapped[str] = mapped_column(String(3))
    gross_amount: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    due_date: Mapped[date] = mapped_column()
    allowed_methods: Mapped[list[str]] = mapped_column(JSON, default=list)
    reference_no: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    recurrence: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="funding_pending")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    recipient_details: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    source_evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)
    source_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Deduction(Base):
    __tablename__ = "deductions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_deduction_amount_positive"),
        UniqueConstraint("user_id", "source_key", name="uq_deduction_source_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("payment_obligations.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    currency: Mapped[str] = mapped_column(String(3))
    condition: Mapped[str | None] = mapped_column(String(500), nullable=True)
    effective_status: Mapped[str] = mapped_column(String(24), default="pending_review")
    source_document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id"), nullable=True
    )
    source_evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)
    source_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Income(Base):
    __tablename__ = "incomes"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_income_amount_positive"),
        UniqueConstraint("user_id", "source_key", name="uq_income_source_key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(3))
    amount: Mapped[Decimal] = mapped_column(Numeric(20, 6))
    expected_date: Mapped[date | None] = mapped_column(nullable=True)
    condition: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="pending_review")
    source_document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id"), nullable=True
    )
    source_evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)
    source_key: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserRevision(Base):
    __tablename__ = "a_user_revisions"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, default=0)


class DocumentEvent(Base):
    __tablename__ = "a_document_events"

    event_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
