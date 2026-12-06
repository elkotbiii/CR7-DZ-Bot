from bot.db.models import Base, NotificationOutbox
from bot.services.notifications import build_fulfillment_notification


def test_notification_outbox_table_is_part_of_database_metadata():
    assert "cr7_notification_outbox" in Base.metadata.tables
    constraints = {item.name for item in NotificationOutbox.__table__.constraints}
    assert "uq_cr7_notification_event_key" in constraints
    assert "ck_cr7_notification_status" in constraints
    assert "order_id" in NotificationOutbox.__table__.columns
    assert "deposit_id" in NotificationOutbox.__table__.columns
    assert NotificationOutbox.__table__.c.order_id.nullable is True
    assert NotificationOutbox.__table__.c.deposit_id.nullable is True
    assert "ck_cr7_notification_one_source" in constraints
    assert "recipient_telegram_id" in NotificationOutbox.__table__.columns
    assert "attempts" in NotificationOutbox.__table__.columns


def test_fulfillment_notification_templates_are_plain_text_and_status_specific():
    processing = build_fulfillment_notification(
        order_id=42, fulfillment_status="processing"
    )
    assert "طلبك" in processing
    assert "#42" in processing
    assert "قيد المعالجة" in processing

    rejected = build_fulfillment_notification(
        order_id=43,
        fulfillment_status="rejected",
        rejection_reason="<لا يمكن التنفيذ>",
    )
    assert "مرفوض" in rejected
    assert "<لا يمكن التنفيذ>" in rejected


def test_notification_template_rejects_unexpected_fulfillment_status():
    try:
        build_fulfillment_notification(order_id=1, fulfillment_status="paid")
    except ValueError:
        pass
    else:
        raise AssertionError("payment state must not be accepted as a fulfillment event")


def test_deposit_admin_detail_repository_is_exposed_without_receipt_file_id():
    from bot.db import repositories

    assert callable(repositories.get_deposit_admin_detail)
    # The admin detail response intentionally exposes only a receipt-presence flag;
    # the private Telegram file identifier is retrieved through the protected receipt command.
    import inspect

    source = inspect.getsource(repositories.get_deposit_admin_detail)
    assert '"has_receipt": bool(deposit.receipt_file_id)' in source
    assert '"receipt_file_id": deposit.receipt_file_id' not in source
    assert "NotificationOutbox.deposit_id == deposit_id" in source
    assert 'AuditLog.target_type == "deposit"' in source


def test_deposit_outbox_messages_use_real_line_breaks():
    import inspect

    from bot.db.repositories import attach_deposit_receipt, create_deposit_request

    for function in (create_deposit_request, attach_deposit_receipt):
        source = inspect.getsource(function)
        assert r"\\n" not in source
        assert r"\n" in source


def test_deposit_approval_locks_rows_and_ledger_reference_is_unique():
    import inspect

    from bot.db import repositories
    from bot.db.models import WalletLedger

    source = inspect.getsource(repositories.approve_deposit_request)
    assert source.count(".with_for_update()") >= 2
    assert 'deposit.status != "awaiting_admin"' in source
    assert WalletLedger.__table__.c.reference.unique is True


def test_deposit_notification_migration_refuses_lossy_downgrade():
    from pathlib import Path

    migration = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "0005_deposit_notification_outbox.py"
    ).read_text(encoding="utf-8")
    guard = migration.index("cannot downgrade notification outbox while deposit notifications exist")
    destructive = migration.index("op.drop_column(")
    assert '"deposit_id"' in migration[destructive:destructive + 120]
    assert "WHERE deposit_id IS NOT NULL" in migration
    assert guard < destructive
