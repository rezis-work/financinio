"""rs_ge_integration

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-11-29 15:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rs_ge_connections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("su_encrypted", sa.Text(), nullable=False),
        sa.Column("sp_encrypted", sa.Text(), nullable=False),
        sa.Column("service_user_masked", sa.String(80), nullable=False),
        sa.Column("tin", sa.String(32), nullable=False),
        sa.Column("rs_user_id", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("un_id", sa.Integer(), nullable=True),
        sa.Column("taxpayer_name", sa.String(240), nullable=True),
        sa.Column("legal_form", sa.String(120), nullable=True),
        sa.Column("taxpayer_status", sa.String(80), nullable=True),
        sa.Column("is_vat_payer", sa.Boolean(), nullable=True),
        sa.Column("address", sa.String(300), nullable=True),
        sa.Column("nace_codes", sa.JSON(), nullable=False),
        sa.Column("is_connected", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("sms_2fa_activated", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("last_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("cached_snapshot", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_rs_ge_connections_user"),
    )

    op.create_table(
        "rs_ge_document_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "transaction_id",
            sa.Uuid(),
            sa.ForeignKey("transactions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("doc_kind", sa.String(16), nullable=False),
        sa.Column("rs_doc_id", sa.String(64), nullable=False),
        sa.Column("doc_number", sa.String(80), nullable=True),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("counterparty_tin", sa.String(32), nullable=True),
        sa.Column("counterparty_name", sa.String(240), nullable=True),
        sa.Column("doc_date", sa.Date(), nullable=True),
        sa.Column("amount_gel", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("status_code", sa.String(32), nullable=True),
        sa.Column("status_label", sa.String(64), nullable=True),
        sa.Column("needs_action", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("match_confidence", sa.Numeric(4, 2), nullable=True),
        sa.Column("raw_summary", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "doc_kind", "rs_doc_id", name="uq_rs_ge_doc_user_kind_id"),
    )
    op.create_index("ix_rs_ge_doc_user_tx", "rs_ge_document_links", ["user_id", "transaction_id"])
    op.create_index("ix_rs_ge_doc_user_date", "rs_ge_document_links", ["user_id", "doc_date"])


def downgrade() -> None:
    op.drop_index("ix_rs_ge_doc_user_date", table_name="rs_ge_document_links")
    op.drop_index("ix_rs_ge_doc_user_tx", table_name="rs_ge_document_links")
    op.drop_table("rs_ge_document_links")
    op.drop_table("rs_ge_connections")
