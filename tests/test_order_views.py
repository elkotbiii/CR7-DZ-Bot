from datetime import datetime, timezone

from bot.handlers.order_views import (
    FULFILLMENT_LABELS,
    NOTIFICATION_LABELS,
    PAYMENT_LABELS,
    customer_order_card,
)


def test_payment_fulfillment_and_notification_are_separate_dimensions():
    assert PAYMENT_LABELS["paid"] == "مدفوع"
    assert FULFILLMENT_LABELS["processing"] == "قيد المعالجة"
    assert NOTIFICATION_LABELS["failed"] == "فشل الإرسال"
    # A paid order may still be processing, and its notification may have failed.
    assert PAYMENT_LABELS["paid"] != FULFILLMENT_LABELS["processing"]
    assert NOTIFICATION_LABELS["failed"] != FULFILLMENT_LABELS["processing"]


def test_customer_order_card_escapes_untrusted_fields_and_shows_all_statuses():
    card = customer_order_card({
        "id": 12,
        "order_uuid": "12345678-1234-4234-8234-123456789012",
        "service_id": "ff<service>",
        "item_ref": "pack & offer",
        "total_minor": 12345,
        "currency": "DZD",
        "created_at": datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc),
        "payment_status": "paid",
        "fulfillment_status": "processing",
        "notification_status": "failed",
        "provider_status": None,
        "estimated_completion_at": None,
        "rejection_reason": None,
    })
    assert "مدفوع" in card
    assert "قيد المعالجة" in card
    assert "فشل الإرسال" in card
    assert "ff&lt;service&gt;" in card
    assert "pack &amp; offer" in card
    assert "123.45 DZD" in card
