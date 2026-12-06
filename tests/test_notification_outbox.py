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
