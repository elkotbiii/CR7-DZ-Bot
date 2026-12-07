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


def build_deposit_notification(
    *, deposit_id: int, outcome: str, credit_minor: int | None = None,
    rejection_reason: str | None = None,
) -> str:
    """Build a plain-text customer message for a reviewed deposit request."""
    if outcome == "approved":
        if credit_minor is None or credit_minor <= 0:
            raise ValueError("A positive credited amount is required for approval")
        amount = f"{credit_minor // 100}.{credit_minor % 100:02d} USD"
        lines = [
            "🇩🇿 تم اعتماد طلب الشحن في CR7-DZ",
            f"رقم الطلب: #{deposit_id}",
            f"تمت إضافة {amount} إلى محفظتك.",
            "يمكنك مراجعة رصيدك من داخل البوت.",
        ]
    elif outcome == "rejected":
        reason = (rejection_reason or "").strip()
        if not reason:
            raise ValueError("A rejection reason is required")
        lines = [
            "🇩🇿 تحديث طلب الشحن في CR7-DZ",
            f"رقم الطلب: #{deposit_id}",
            "حالة الطلب: مرفوض",
            f"السبب: {reason[:1000]}",
            "إذا كنت ترى أن هناك خطأ، تواصل مع الإدارة.",
        ]
    else:
        raise ValueError("Unsupported deposit notification outcome")
    return "\\n".join(lines)
