"""Add explicit order lifecycle and provider tracking fields.

Revision ID: 0002_order_lifecycle
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_order_lifecycle"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("cr7_orders")}
    columns = (
        ("payment_status", sa.String(length=32), "unpaid"),
        ("fulfillment_status", sa.String(length=40), "not_started"),
        ("notification_status", sa.String(length=16), "pending"),
        ("provider_status", sa.String(length=64), None),
        ("provider_order_id", sa.String(length=128), None),
        ("estimated_completion_at", sa.DateTime(timezone=True), None),
        ("rejection_reason", sa.Text(), None),
        ("submitted_at", sa.DateTime(timezone=True), None),
        ("completed_at", sa.DateTime(timezone=True), None),
    )
    for name, column_type, default in columns:
        if name not in existing_columns:
            kwargs = {"nullable": name not in {"payment_status", "fulfillment_status", "notification_status"}}
            if default is not None:
                kwargs["server_default"] = sa.text(f"'{default}'")
            op.add_column("cr7_orders", sa.Column(name, column_type, **kwargs))

    inspector = sa.inspect(bind)
    existing_checks = {item["name"] for item in inspector.get_check_constraints("cr7_orders")}
    checks = (
        (
            "ck_cr7_order_payment_status",
            "payment_status IN ('unpaid', 'pending', 'paid', 'refund_pending', 'refunded', 'refund_failed', 'disputed')",
        ),
        (
            "ck_cr7_order_fulfillment_status",
            "fulfillment_status IN ('not_started', 'pending', 'processing', 'completed', 'rejected', 'failed', 'awaiting_provider_review')",
        ),
        (
            "ck_cr7_order_notification_status",
            "notification_status IN ('pending', 'sent', 'failed')",
        ),
    )
    for name, condition in checks:
        if name not in existing_checks:
            op.create_check_constraint(name, "cr7_orders", condition)


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_checks = {item["name"] for item in inspector.get_check_constraints("cr7_orders")}
    for name in (
        "ck_cr7_order_notification_status",
        "ck_cr7_order_fulfillment_status",
        "ck_cr7_order_payment_status",
    ):
        if name in existing_checks:
            op.drop_constraint(name, "cr7_orders", type_="check")

    inspector = sa.inspect(bind)
    existing_columns = {column["name"] for column in inspector.get_columns("cr7_orders")}
    for name in (
        "completed_at",
        "submitted_at",
        "rejection_reason",
        "estimated_completion_at",
        "provider_order_id",
        "provider_status",
        "notification_status",
        "fulfillment_status",
        "payment_status",
    ):
        if name in existing_columns:
            op.drop_column("cr7_orders", name)
