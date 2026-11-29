from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Date, DateTime, ForeignKey, Index, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class SplitExpense(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Shared expense / IOU record tracking who owes the user or whom the user owes."""

    __tablename__ = "split_expenses"
    __table_args__ = (
        Index("ix_splits_user_status", "user_id", "status"),
        Index("ix_splits_user_counterparty", "user_id", "counterparty"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    counterparty: Mapped[str] = mapped_column(String(120), nullable=False)
    direction: Mapped[str] = mapped_column(
        String(24), default="owed_to_me", nullable=False
    )  # owed_to_me | i_owe
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    share_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    settled_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    currency: Mapped[str] = mapped_column(String(3), default="GEL", nullable=False)
    occurred_at: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="open", server_default="open", nullable=False
    )  # open | partial | settled
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
