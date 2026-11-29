"""tax_ie_and_splits_iou

Revision ID: a1b2c3d4e5f6
Revises: 9d0e1f2a3b4c
Create Date: 2026-11-29 15:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "9d0e1f2a3b4c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tax_settings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("regime", sa.String(32), nullable=False, server_default="ge_ie_1pct"),
        sa.Column("tax_rate_pct", sa.Numeric(5, 2), nullable=False, server_default="1.00"),
        sa.Column("annual_threshold_gel", sa.Numeric(14, 2), nullable=False, server_default="500000.00"),
        sa.Column("taxpayer_id", sa.String(32), nullable=True),
        sa.Column("auto_tag_inflows", sa.Boolean(), nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_tax_settings_user"),
    )

    op.create_table(
        "tax_income_entries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), sa.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("client_name", sa.String(160), nullable=False),
        sa.Column("invoice_ref", sa.String(80), nullable=True),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("nbg_rate", sa.Numeric(12, 6), nullable=False, server_default="1.000000"),
        sa.Column("gel_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("tax_rate_pct", sa.Numeric(5, 2), nullable=False, server_default="1.00"),
        sa.Column("tax_due_gel", sa.Numeric(14, 2), nullable=False),
        sa.Column("is_declared", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tax_income_user_date", "tax_income_entries", ["user_id", "received_date"])
    op.create_index("ix_tax_income_user_tx", "tax_income_entries", ["user_id", "transaction_id"])

    op.create_table(
        "split_expenses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), sa.ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("counterparty", sa.String(120), nullable=False),
        sa.Column("direction", sa.String(24), nullable=False, server_default="owed_to_me"),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("share_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("settled_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="GEL"),
        sa.Column("occurred_at", sa.Date(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_splits_user_status", "split_expenses", ["user_id", "status"])
    op.create_index("ix_splits_user_counterparty", "split_expenses", ["user_id", "counterparty"])


def downgrade() -> None:
    op.drop_index("ix_splits_user_counterparty", table_name="split_expenses")
    op.drop_index("ix_splits_user_status", table_name="split_expenses")
    op.drop_table("split_expenses")

    op.drop_index("ix_tax_income_user_tx", table_name="tax_income_entries")
    op.drop_index("ix_tax_income_user_date", table_name="tax_income_entries")
    op.drop_table("tax_income_entries")

    op.drop_table("tax_settings")
