"""Plain-text customer notification templates for order lifecycle events."""

FULFILLMENT_MESSAGES = {
    "processing": "قيد المعالجة",
    "completed": "مكتمل",
    "rejected": "مرفوض",
}


def build_fulfillment_notification(
    *, order_id: int, fulfillment_status: str, rejection_reason: str | None = None
) -> str:
    """Build a Telegram-safe plain-text message without HTML parsing."""
    label = FULFILLMENT_MESSAGES.get(fulfillment_status)
    if label is None:
        raise ValueError("Unsupported fulfillment notification status")

    lines = [
        "🇩🇿 تحديث طلبك في CR7-DZ",
        f"رقم الطلب: #{order_id}",
        f"حالة التنفيذ: {label}",
    ]
    if fulfillment_status == "rejected" and rejection_reason:
        lines.append(f"السبب: {rejection_reason[:1000]}")
    lines.append("شكرًا لاستخدامك CR7-DZ.")
    return "\n".join(lines)
