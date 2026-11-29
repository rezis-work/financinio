"""Georgia Revenue Service (rs.ge) per-user encrypted connection & synced document links."""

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


class RsGeConnection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Per-user encrypted credentials & cached taxpayer profile for Georgia's rs.ge SOAP APIs."""

    __tablename__ = "rs_ge_connections"
    __table_args__ = (UniqueConstraint("user_id", name="uq_rs_ge_connections_user"),)

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Fernet-encrypted service credentials (never returned to frontend or LLM)
    su_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    sp_encrypted: Mapped[str] = mapped_column(Text, nullable=False)

    # Non-secret identifiers & verified taxpayer metadata
    service_user_masked: Mapped[str] = mapped_column(String(80), nullable=False)
    tin: Mapped[str] = mapped_column(String(32), nullable=False)
    rs_user_id: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    un_id: Mapped[int | None] = mapped_column(Integer, nullable=True)

    taxpayer_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    legal_form: Mapped[str | None] = mapped_column(String(120), nullable=True)
    taxpayer_status: Mapped[str | None] = mapped_column(String(80), nullable=True)
    is_vat_payer: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    address: Mapped[str | None] = mapped_column(String(300), nullable=True)
    nace_codes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)

    is_connected: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    sms_2fa_activated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    last_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Cached lightweight summary for Dashboard & Notification Bell triggers
    cached_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class RsGeDocumentLink(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Synced RS.ge Invoice (NTOS) or WayBill optionally auto-matched to a Financinio transaction."""

    __tablename__ = "rs_ge_document_links"
    __table_args__ = (
        UniqueConstraint("user_id", "doc_kind", "rs_doc_id", name="uq_rs_ge_doc_user_kind_id"),
        Index("ix_rs_ge_doc_user_tx", "user_id", "transaction_id"),
        Index("ix_rs_ge_doc_user_date", "user_id", "doc_date"),
    )

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    doc_kind: Mapped[str] = mapped_column(String(16), nullable=False)  # invoice | waybill
    rs_doc_id: Mapped[str] = mapped_column(String(64), nullable=False)
    doc_number: Mapped[str | None] = mapped_column(String(80), nullable=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # seller | buyer
    counterparty_tin: Mapped[str | None] = mapped_column(String(32), nullable=True)
    counterparty_name: Mapped[str | None] = mapped_column(String(240), nullable=True)
    doc_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_gel: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), server_default="0.00", nullable=False
    )
    status_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status_label: Mapped[str | None] = mapped_column(String(64), nullable=True)
    needs_action: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    match_confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 2), nullable=True)
    raw_summary: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
