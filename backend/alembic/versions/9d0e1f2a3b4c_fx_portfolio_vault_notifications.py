"""fx_portfolio_vault_notifications

Revision ID: 9d0e1f2a3b4c
Revises: 8c9d0e1f2a3b
Create Date: 2026-11-29 10:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d0e1f2a3b4c"
down_revision: str | None = "8c9d0e1f2a3b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. User instant alert preferences
    op.add_column(
        "users",
        sa.Column("email_instant_alerts", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "users",
        sa.Column("email_price_alerts", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "users",
        sa.Column("email_budget_alerts", sa.Boolean(), nullable=False, server_default="true"),
    )

    # 2. Watchlist email notification fields
    op.add_column(
        "market_watchlist_items",
        sa.Column("notify_email", sa.Boolean(), nullable=False, server_default="true"),
    )
    op.add_column(
        "market_watchlist_items",
        sa.Column("last_alert_triggered_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 3. Document Vault metadata on uploaded_documents
    op.add_column("uploaded_documents", sa.Column("merchant_name", sa.String(160), nullable=True))
    op.add_column("uploaded_documents", sa.Column("total_amount", sa.Numeric(14, 2), nullable=True))
    op.add_column("uploaded_documents", sa.Column("currency", sa.String(3), nullable=True))
    op.add_column("uploaded_documents", sa.Column("document_date", sa.Date(), nullable=True))
    op.add_column("uploaded_documents", sa.Column("return_by_date", sa.Date(), nullable=True))
    op.add_column("uploaded_documents", sa.Column("warranty_expires_at", sa.Date(), nullable=True))
    op.add_column("uploaded_documents", sa.Column("notes", sa.Text(), nullable=True))

    # 4. Real Portfolio Holdings table
    op.create_table(
        "portfolio_holdings",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("symbol", sa.String(24), nullable=False),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("asset_type", sa.String(20), nullable=False, server_default="stock"),
        sa.Column("quantity", sa.Numeric(18, 6), nullable=False),
        sa.Column("avg_cost", sa.Numeric(14, 4), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "symbol", name="uq_holding_user_symbol"),
    )
    op.create_index("ix_portfolio_holdings_user", "portfolio_holdings", ["user_id"])

    # 5. User Notifications table
    op.create_table(
        "user_notifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False, server_default="info"),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("action_url", sa.String(240), nullable=True),
        sa.Column("dedupe_key", sa.String(120), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_notifications_user_read_created",
        "user_notifications",
        ["user_id", "is_read", "created_at"],
    )
    op.create_index("ix_notifications_user_dedupe", "user_notifications", ["user_id", "dedupe_key"])


def downgrade() -> None:
    op.drop_index("ix_notifications_user_dedupe", table_name="user_notifications")
    op.drop_index("ix_notifications_user_read_created", table_name="user_notifications")
    op.drop_table("user_notifications")

    op.drop_index("ix_portfolio_holdings_user", table_name="portfolio_holdings")
    op.drop_table("portfolio_holdings")

    op.drop_column("uploaded_documents", "notes")
    op.drop_column("uploaded_documents", "warranty_expires_at")
    op.drop_column("uploaded_documents", "return_by_date")
    op.drop_column("uploaded_documents", "document_date")
    op.drop_column("uploaded_documents", "currency")
    op.drop_column("uploaded_documents", "total_amount")
    op.drop_column("uploaded_documents", "merchant_name")

    op.drop_column("market_watchlist_items", "last_alert_triggered_at")
    op.drop_column("market_watchlist_items", "notify_email")

    op.drop_column("users", "email_budget_alerts")
    op.drop_column("users", "email_price_alerts")
    op.drop_column("users", "email_instant_alerts")
