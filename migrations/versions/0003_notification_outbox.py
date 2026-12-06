"""Create durable, deduplicated Telegram notification outbox.

Revision ID: 0003_notification_outbox
Revises: 0002_order_lifecycle
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_notification_outbox"
down_revision = "0002_order_lifecycle"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "cr7_notification_outbox" not in inspector.get_table_names():
        op.create_table(
            "cr7_notification_outbox",
            sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
            sa.Column(
                "order_id",
                sa.BigInteger(),
                sa.ForeignKey("cr7_orders.id", ondelete="RESTRICT"),
                nullable=False,
            ),
            sa.Column("event_key", sa.String(length=180), nullable=False),
            sa.Column("recipient_telegram_id", sa.BigInteger(), nullable=False),
            sa.Column("message_text", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
            sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
            sa.Column("telegram_message_id", sa.BigInteger(), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("event_key", name="uq_cr7_notification_event_key"),
            sa.CheckConstraint(
                "status IN ('pending', 'sending', 'sent', 'failed', 'unknown')",
                name="ck_cr7_notification_status",
            ),
        )

    inspector = sa.inspect(bind)
    indexes = {item["name"] for item in inspector.get_indexes("cr7_notification_outbox")}
    if "ix_cr7_notification_outbox_order_id" not in indexes:
        op.create_index(
            "ix_cr7_notification_outbox_order_id",
            "cr7_notification_outbox",
            ["order_id"],
        )
    if "ix_cr7_notification_outbox_recipient_telegram_id" not in indexes:
        op.create_index(
            "ix_cr7_notification_outbox_recipient_telegram_id",
            "cr7_notification_outbox",
            ["recipient_telegram_id"],
        )


def downgrade():
    bind = op.get_bind()
    if "cr7_notification_outbox" in sa.inspect(bind).get_table_names():
        op.drop_table("cr7_notification_outbox")
