from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class TaxSettings(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user Freelancer / Georgian 1% Individual Entrepreneur (IE) tax configuration."""

    __tablename__ = "tax_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_tax_settings_user"),)

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    regime: Mapped[str] = mapped_column(
        String(32), default="ge_ie_1pct", server_default="ge_ie_1pct", nullable=False
    )  # ge_ie_1pct | ge_ie_3pct | custom_freelance
    tax_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("1.00"), server_default="1.00", nullable=False
    )
    annual_threshold_gel: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("500000.00"), server_default="500000.00", nullable=False
    )
    taxpayer_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auto_tag_inflows: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    # Accounting, Invoicing & Safe-Draw Reserve Profile
    business_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    business_address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    bank_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    iban_gel: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iban_usd: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iban_eur: Mapped[str | None] = mapped_column(String(64), nullable=True)
    swift_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    accountant_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vat_threshold_gel: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("100000.00"), server_default="100000.00", nullable=False
    )
    reserve_tax_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("1.00"), server_default="1.00", nullable=False
    )
    reserve_ops_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("15.00"), server_default="15.00", nullable=False
    )
    reserve_savings_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("20.00"), server_default="20.00", nullable=False
    )


class TaxIncomeEntry(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Taxable freelance/IE income receipt converted via official NBG rate on payment date."""

    __tablename__ = "tax_income_entries"
    __table_args__ = (
        Index("ix_tax_income_user_date", "user_id", "received_date"),
        Index("ix_tax_income_user_tx", "user_id", "transaction_id"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    client_name: Mapped[str] = mapped_column(String(160), nullable=False)
    invoice_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    nbg_rate: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal("1.000000"), nullable=False
    )
    gel_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    tax_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("1.00"), nullable=False
    )
    tax_due_gel: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    is_declared: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    is_georgian_source: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
