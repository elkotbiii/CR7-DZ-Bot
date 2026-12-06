"""Add deposit requests and make new customer wallets USD-denominated.

Revision ID: 0004_deposit_wallet
Revises: 0003_notification_outbox
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_deposit_wallet"
down_revision = "0003_notification_outbox"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "cr7_app_settings" not in inspector.get_table_names():
        op.create_table(
            "cr7_app_settings",
            sa.Column("key", sa.String(length=96), primary_key=True),
            sa.Column("value", sa.String(length=255), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    inspector = sa.inspect(bind)
    if "cr7_deposit_requests" not in inspector.get_table_names():
        op.create_table(
            "cr7_deposit_requests",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column(
                "user_id",
                sa.Integer(),
                sa.ForeignKey("cr7_users.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("payment_method", sa.String(length=16), nullable=False),
            sa.Column("amount_dzd", sa.BigInteger(), nullable=False),
            sa.Column("exchange_rate", sa.String(length=32), nullable=False),
            sa.Column("quoted_credit_minor", sa.BigInteger(), nullable=False),
            sa.Column("approved_credit_minor", sa.BigInteger(), nullable=True),
            sa.Column("status", sa.String(length=24), server_default="awaiting_receipt", nullable=False),
            sa.Column("transaction_reference", sa.String(length=180), nullable=True),
            sa.Column("receipt_file_id", sa.String(length=255), nullable=True),
            sa.Column("receipt_file_unique_id", sa.String(length=255), nullable=True),
            sa.Column("rejection_reason", sa.Text(), nullable=True),
            sa.Column("reviewed_by_telegram_id", sa.BigInteger(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint(
                "payment_method IN ('oxapay', 'binance', 'bybit', 'ccp', 'baridimob')",
                name="ck_cr7_deposit_method",
            ),
            sa.CheckConstraint(
                "status IN ('awaiting_receipt', 'awaiting_admin', 'approved', 'rejected')",
                name="ck_cr7_deposit_status",
            ),
            sa.CheckConstraint("amount_dzd > 0", name="ck_cr7_deposit_amount_positive"),
            sa.CheckConstraint("quoted_credit_minor > 0", name="ck_cr7_deposit_quote_positive"),
            sa.CheckConstraint(
                "approved_credit_minor IS NULL OR approved_credit_minor > 0",
                name="ck_cr7_deposit_approved_positive",
            ),
        )

    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("cr7_deposit_requests")}
    if "ix_cr7_deposit_requests_user_id" not in indexes:
        op.create_index("ix_cr7_deposit_requests_user_id", "cr7_deposit_requests", ["user_id"])
    if "ix_cr7_deposit_requests_status" not in indexes:
        op.create_index("ix_cr7_deposit_requests_status", "cr7_deposit_requests", ["status"])

    # Existing wallets were initialized empty in the first CR7-DZ release.
    # Only zero-value wallets are safely re-denominated; never reinterpret non-zero balances.
    op.execute(
        "UPDATE cr7_wallets SET currency = 'USD' "
        "WHERE balance_minor = 0 AND held_minor = 0"
    )
    op.execute(
        "ALTER TABLE cr7_wallets ALTER COLUMN currency SET DEFAULT 'USD'"
    )
    op.execute(
        "INSERT INTO cr7_app_settings (key, value) "
        "VALUES ('dzd_per_usd', '250') ON CONFLICT (key) DO NOTHING"
    )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "cr7_deposit_requests" in inspector.get_table_names():
        op.drop_table("cr7_deposit_requests")
    if "cr7_app_settings" in inspector.get_table_names():
        op.drop_table("cr7_app_settings")
    # Keep USD as the wallet default: existing balances are already denominated in USD.
