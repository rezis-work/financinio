"""bank_loans_studio

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-11-30 14:22:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tracked_loans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "recurring_item_id",
            sa.Uuid(),
            sa.ForeignKey("recurring_items.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("lender_name", sa.String(120), nullable=False),
        sa.Column("loan_type", sa.String(24), nullable=False, server_default="mortgage"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="GEL"),
        sa.Column("principal", sa.Numeric(14, 2), nullable=False),
        sa.Column("down_payment", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("remaining_balance", sa.Numeric(14, 2), nullable=False),
        sa.Column("term_months", sa.Integer(), nullable=False),
        sa.Column("repayment_method", sa.String(20), nullable=False, server_default="annuity"),
        sa.Column("rate_type", sa.String(16), nullable=False, server_default="fixed"),
        sa.Column("nominal_rate_pct", sa.Numeric(6, 3), nullable=False),
        sa.Column("index_name", sa.String(24), nullable=True),
        sa.Column("index_rate_pct", sa.Numeric(6, 3), nullable=False, server_default="0.000"),
        sa.Column("spread_pct", sa.Numeric(6, 3), nullable=False, server_default="0.000"),
        sa.Column("hybrid_fixed_months", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hybrid_followup_rate_pct", sa.Numeric(6, 3), nullable=False, server_default="0.000"),
        sa.Column("origination_fee_pct", sa.Numeric(6, 3), nullable=False, server_default="0.000"),
        sa.Column("origination_fee_flat", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("notary_appraisal_fee", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("monthly_insurance_pct", sa.Numeric(6, 4), nullable=False, server_default="0.0000"),
        sa.Column("early_repayment_fee_pct", sa.Numeric(5, 2), nullable=False, server_default="2.00"),
        sa.Column("grace_months", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("grace_mode", sa.String(24), nullable=False, server_default="interest_only"),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("payment_day", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("extra_monthly_payment", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("extra_payment_strategy", sa.String(20), nullable=False, server_default="shorten_term"),
        sa.Column("lump_sum_payments", sa.JSON(), nullable=False),
        sa.Column("computed_monthly_payment", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("computed_effective_apr_pct", sa.Numeric(6, 3), nullable=False, server_default="0.000"),
        sa.Column("computed_total_interest", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_tracked_loans_user_status", "tracked_loans", ["user_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_tracked_loans_user_status", table_name="tracked_loans")
    op.drop_table("tracked_loans")
