"""Tracked Bank Loans, Mortgages & Refinancing Studio Models."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class TrackedLoan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Saved or active bank loan/mortgage linked optionally to a Liability Account & Recurring Bill."""

    __tablename__ = "tracked_loans"
    __table_args__ = (Index("ix_tracked_loans_user_status", "user_id", "status"),)

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    recurring_item_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("recurring_items.id", ondelete="SET NULL"), nullable=True
    )

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    lender_name: Mapped[str] = mapped_column(String(120), nullable=False)
    loan_type: Mapped[str] = mapped_column(
        String(24), default="mortgage", server_default="mortgage", nullable=False
    )  # mortgage | consumer | auto | business | custom
    currency: Mapped[str] = mapped_column(String(3), default="GEL", server_default="GEL", nullable=False)

    principal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    down_payment: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    remaining_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    term_months: Mapped[int] = mapped_column(Integer, nullable=False)

    repayment_method: Mapped[str] = mapped_column(
        String(20), default="annuity", server_default="annuity", nullable=False
    )  # annuity | differentiated
    rate_type: Mapped[str] = mapped_column(
        String(16), default="fixed", server_default="fixed", nullable=False
    )  # fixed | floating | hybrid
    nominal_rate_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    index_name: Mapped[str | None] = mapped_column(String(24), nullable=True)  # nbg_refi | sofr | euribor
    index_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    spread_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    hybrid_fixed_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    hybrid_followup_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("0.000"), server_default="0.000", nullable=False
    )

    origination_fee_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    origination_fee_flat: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    notary_appraisal_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    monthly_insurance_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 4), default=Decimal("0.0000"), server_default="0.0000", nullable=False
    )
    early_repayment_fee_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("2.00"), server_default="2.00", nullable=False
    )

    grace_months: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    grace_mode: Mapped[str] = mapped_column(
        String(24), default="interest_only", server_default="interest_only", nullable=False
    )

    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_day: Mapped[int] = mapped_column(Integer, default=15, server_default="15", nullable=False)
    extra_monthly_payment: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    extra_payment_strategy: Mapped[str] = mapped_column(
        String(20), default="shorten_term", server_default="shorten_term", nullable=False
    )
    lump_sum_payments: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    computed_monthly_payment: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    computed_effective_apr_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 3), default=Decimal("0.000"), server_default="0.000", nullable=False
    )
    computed_total_interest: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), default="active", server_default="active", nullable=False
    )  # active | paid_off | draft_offer
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
