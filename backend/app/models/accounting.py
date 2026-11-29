"""Accounting Suite Models: Bilingual Client Invoices (AR) & Georgian Tax Compliance Calendar."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ClientInvoice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Bilingual (EN/KA) client invoice with AR tracking and automatic 1% IE & RS.ge linkage."""

    __tablename__ = "client_invoices"
    __table_args__ = (
        Index("ix_client_invoices_user_status", "user_id", "status"),
        Index("ix_client_invoices_user_due", "user_id", "due_date"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    invoice_number: Mapped[str] = mapped_column(String(48), nullable=False)
    language: Mapped[str] = mapped_column(
        String(16), default="bilingual", server_default="bilingual", nullable=False
    )  # bilingual | en | ka
    status: Mapped[str] = mapped_column(
        String(16), default="draft", server_default="draft", nullable=False
    )  # draft | sent | paid | overdue | cancelled

    client_name: Mapped[str] = mapped_column(String(180), nullable=False)
    client_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    client_tin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    client_address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    is_georgian_client: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )

    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    paid_at: Mapped[date | None] = mapped_column(Date, nullable=True)

    currency: Mapped[str] = mapped_column(
        String(3), default="USD", server_default="USD", nullable=False
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    vat_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    vat_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    tax_income_entry_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("tax_income_entries.id", ondelete="SET NULL"), nullable=True
    )
    rs_invoice_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class TaxFilingChecklist(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user Georgian statutory tax filing archive (15th monthly, property tax, annual income)."""

    __tablename__ = "tax_filing_checklists"
    __table_args__ = (
        UniqueConstraint("user_id", "period_key", name="uq_tax_filing_user_period"),
        Index("ix_tax_filing_user_due", "user_id", "due_date"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    period_key: Mapped[str] = mapped_column(String(48), nullable=False)
    filing_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), default="upcoming", server_default="upcoming", nullable=False
    )  # upcoming | filed | not_applicable
    filed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rs_confirmation_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tax_amount_gel: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    vault_document_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("uploaded_documents.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
