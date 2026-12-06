"""Allow the durable notification outbox to target deposit events.

Revision ID: 0005_deposit_notification_outbox
Revises: 0004_deposit_wallet
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_deposit_notification_outbox"
down_revision = "0004_deposit_wallet"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "cr7_notification_outbox" not in tables or "cr7_deposit_requests" not in tables:
        raise RuntimeError("notification outbox and deposit tables must exist before migration")

    columns = {item["name"]: item for item in inspector.get_columns("cr7_notification_outbox")}
    if "deposit_id" not in columns:
        op.add_column(
            "cr7_notification_outbox",
            sa.Column("deposit_id", sa.BigInteger(), nullable=True),
        )

    columns = {item["name"]: item for item in sa.inspect(bind).get_columns("cr7_notification_outbox")}
    if columns["order_id"]["nullable"] is False:
        op.alter_column("cr7_notification_outbox", "order_id", existing_type=sa.BigInteger(), nullable=True)

    foreign_keys = sa.inspect(bind).get_foreign_keys("cr7_notification_outbox")
    has_deposit_foreign_key = any(item.get("constrained_columns") == ["deposit_id"] for item in foreign_keys)
    if not has_deposit_foreign_key:
        op.create_foreign_key(
            "fk_cr7_notification_outbox_deposit_id_cr7_deposit_requests",
            "cr7_notification_outbox",
            "cr7_deposit_requests",
            ["deposit_id"],
            ["id"],
            ondelete="RESTRICT",
        )

    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("cr7_notification_outbox")}
    if "ix_cr7_notification_outbox_deposit_id" not in indexes:
        op.create_index(
            "ix_cr7_notification_outbox_deposit_id",
            "cr7_notification_outbox",
            ["deposit_id"],
        )

    constraints = {item.get("name") for item in sa.inspect(bind).get_check_constraints("cr7_notification_outbox")}
    if "ck_cr7_notification_one_source" not in constraints:
        op.create_check_constraint(
            "ck_cr7_notification_one_source",
            "cr7_notification_outbox",
            "(order_id IS NOT NULL AND deposit_id IS NULL) OR "
            "(order_id IS NULL AND deposit_id IS NOT NULL)",
        )


def downgrade():
    bind = op.get_bind()
    deposit_notifications = bind.execute(
        sa.text("SELECT COUNT(*) FROM cr7_notification_outbox WHERE deposit_id IS NOT NULL")
    ).scalar_one()
    if deposit_notifications:
        raise RuntimeError(
            "cannot downgrade notification outbox while deposit notifications exist; "
            "archive or remove them explicitly before retrying"
        )
    inspector = sa.inspect(bind)
    if "cr7_notification_outbox" not in inspector.get_table_names():
        return
    constraints = {item.get("name") for item in inspector.get_check_constraints("cr7_notification_outbox")}
    if "ck_cr7_notification_one_source" in constraints:
        op.drop_constraint("ck_cr7_notification_one_source", "cr7_notification_outbox", type_="check")
    foreign_keys = {item.get("name") for item in sa.inspect(bind).get_foreign_keys("cr7_notification_outbox")}
    if "fk_cr7_notification_outbox_deposit_id_cr7_deposit_requests" in foreign_keys:
        op.drop_constraint(
            "fk_cr7_notification_outbox_deposit_id_cr7_deposit_requests",
            "cr7_notification_outbox",
            type_="foreignkey",
        )
    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("cr7_notification_outbox")}
    if "ix_cr7_notification_outbox_deposit_id" in indexes:
        op.drop_index("ix_cr7_notification_outbox_deposit_id", table_name="cr7_notification_outbox")
    columns = {item["name"]: item for item in sa.inspect(bind).get_columns("cr7_notification_outbox")}
    if "deposit_id" in columns:
        op.drop_column("cr7_notification_outbox", "deposit_id")
    columns = {item["name"]: item for item in sa.inspect(bind).get_columns("cr7_notification_outbox")}
    if columns["order_id"]["nullable"] is True:
        op.alter_column("cr7_notification_outbox", "order_id", existing_type=sa.BigInteger(), nullable=False)
