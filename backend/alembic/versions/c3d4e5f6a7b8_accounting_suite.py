"""accounting_suite

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-11-29 17:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Business & Reverse-Charge VAT flags on transactions
    op.add_column(
        "transactions",
        sa.Column("is_business", sa.Boolean(), nullable=False, server_default="false"),
    )
    op.add_column(
        "transactions",
        sa.Column("is_reverse_charge_vat", sa.Boolean(), nullable=False, server_default="false"),
    )

    # 2. Georgian-source VAT flag on tax_income_entries
    op.add_column(
        "tax_income_entries",
        sa.Column("is_georgian_source", sa.Boolean(), nullable=False, server_default="false"),
    )

    # 3. Business/Invoice profile, Accountant Email, VAT threshold & Safe-Draw Reserve % on tax_settings
    op.add_column("tax_settings", sa.Column("business_name", sa.String(180), nullable=True))
    op.add_column("tax_settings", sa.Column("business_address", sa.String(300), nullable=True))
    op.add_column("tax_settings", sa.Column("bank_name", sa.String(120), nullable=True))
    op.add_column("tax_settings", sa.Column("iban_gel", sa.String(64), nullable=True))
    op.add_column("tax_settings", sa.Column("iban_usd", sa.String(64), nullable=True))
    op.add_column("tax_settings", sa.Column("iban_eur", sa.String(64), nullable=True))
    op.add_column("tax_settings", sa.Column("swift_code", sa.String(32), nullable=True))
    op.add_column("tax_settings", sa.Column("accountant_email", sa.String(255), nullable=True))
    op.add_column(
        "tax_settings",
        sa.Column(
            "vat_threshold_gel", sa.Numeric(14, 2), nullable=False, server_default="100000.00"
        ),
    )
    op.add_column(
        "tax_settings",
        sa.Column("reserve_tax_pct", sa.Numeric(5, 2), nullable=False, server_default="1.00"),
    )
    op.add_column(
        "tax_settings",
        sa.Column("reserve_ops_pct", sa.Numeric(5, 2), nullable=False, server_default="15.00"),
    )
    op.add_column(
        "tax_settings",
        sa.Column("reserve_savings_pct", sa.Numeric(5, 2), nullable=False, server_default="20.00"),
    )

    # 4. Bilingual Client Invoices (AR)
    op.create_table(
        "client_invoices",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_number", sa.String(48), nullable=False),
        sa.Column("language", sa.String(16), nullable=False, server_default="bilingual"),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("client_name", sa.String(180), nullable=False),
        sa.Column("client_email", sa.String(255), nullable=True),
        sa.Column("client_tin", sa.String(32), nullable=True),
        sa.Column("client_address", sa.String(300), nullable=True),
        sa.Column("is_georgian_client", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("paid_at", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("subtotal", sa.Numeric(14, 2), nullable=False),
        sa.Column("vat_rate_pct", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("vat_amount", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "tax_income_entry_id",
            sa.Uuid(),
            sa.ForeignKey("tax_income_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rs_invoice_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_client_invoices_user_status", "client_invoices", ["user_id", "status"])
    op.create_index("ix_client_invoices_user_due", "client_invoices", ["user_id", "due_date"])

    # 5. Georgian Tax Compliance Calendar & Filing Archive
    op.create_table(
        "tax_filing_checklists",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("period_key", sa.String(48), nullable=False),
        sa.Column("filing_type", sa.String(32), nullable=False),
        sa.Column("title", sa.String(180), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="upcoming"),
        sa.Column("filed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rs_confirmation_number", sa.String(80), nullable=True),
        sa.Column("tax_amount_gel", sa.Numeric(14, 2), nullable=False, server_default="0.00"),
        sa.Column(
            "vault_document_id",
            sa.Uuid(),
            sa.ForeignKey("uploaded_documents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "period_key", name="uq_tax_filing_user_period"),
    )
    op.create_index("ix_tax_filing_user_due", "tax_filing_checklists", ["user_id", "due_date"])


def downgrade() -> None:
    op.drop_index("ix_tax_filing_user_due", table_name="tax_filing_checklists")
    op.drop_table("tax_filing_checklists")

    op.drop_index("ix_client_invoices_user_due", table_name="client_invoices")
    op.drop_index("ix_client_invoices_user_status", table_name="client_invoices")
    op.drop_table("client_invoices")

    for col in (
        "reserve_savings_pct",
        "reserve_ops_pct",
        "reserve_tax_pct",
        "vat_threshold_gel",
        "accountant_email",
        "swift_code",
        "iban_eur",
        "iban_usd",
        "iban_gel",
        "bank_name",
        "business_address",
        "business_name",
    ):
        op.drop_column("tax_settings", col)

    op.drop_column("tax_income_entries", "is_georgian_source")
    op.drop_column("transactions", "is_reverse_charge_vat")
    op.drop_column("transactions", "is_business")
