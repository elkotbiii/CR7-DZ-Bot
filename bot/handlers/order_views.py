"""Formatting helpers for order history; status dimensions remain independent."""
import html
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

PAYMENT_LABELS = {
    "unpaid": "غير مدفوع",
    "pending": "الدفع قيد الانتظار",
    "paid": "مدفوع",
    "refund_pending": "الاسترداد قيد الانتظار",
    "refunded": "تم الاسترداد",
    "refund_failed": "فشل الاسترداد",
    "disputed": "متنازع عليه",
}
FULFILLMENT_LABELS = {
    "not_started": "لم يبدأ التنفيذ",
    "pending": "التنفيذ معلق",
    "processing": "قيد المعالجة",
    "completed": "مكتمل",
    "rejected": "مرفوض",
    "failed": "فشل التنفيذ",
    "awaiting_provider_review": "بانتظار مراجعة المزود",
}
NOTIFICATION_LABELS = {
    "pending": "بانتظار الإرسال",
    "sent": "تم الإرسال",
    "failed": "فشل الإرسال",
}


def _date_label(value: datetime | None) -> str:
    if value is None:
        return "غير محدد"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo("Africa/Algiers")).strftime("%Y-%m-%d %H:%M")


def _money_label(amount_minor: int | None, currency: str) -> str:
    if amount_minor is None:
        return "غير محدد"
    whole, fraction = divmod(int(amount_minor), 100)
    return f"{whole:,}.{fraction:02d} {html.escape(currency)}"


def customer_order_card(order: dict) -> str:
    order_ref = html.escape(str(order["order_uuid"])[:8])
    reason = order.get("rejection_reason")
    lines = [
        f"📦 الطلب #{order['id']} · <code>{order_ref}</code>",
        f"الخدمة: <code>{html.escape(str(order['service_id']))}</code>",
        f"الباقة: {html.escape(str(order['item_ref']))}",
        f"القيمة: {_money_label(order['total_minor'], order['currency'])}",
        f"تاريخ الطلب: {_date_label(order['created_at'])}",
        f"الدفع: {PAYMENT_LABELS.get(order['payment_status'], 'حالة غير معروفة')}",
        f"التنفيذ: {FULFILLMENT_LABELS.get(order['fulfillment_status'], 'حالة غير معروفة')}",
        f"الإشعار: {NOTIFICATION_LABELS.get(order['notification_status'], 'حالة غير معروفة')}",
    ]
    if order.get("estimated_completion_at"):
        lines.append(f"الوقت المتوقع: {_date_label(order['estimated_completion_at'])}")
    if reason:
        lines.append(f"سبب الرفض: {html.escape(str(reason)[:300])}")
    return "\n".join(lines)


def admin_order_card(order: dict) -> str:
    customer = html.escape(str(order.get("first_name") or order.get("username") or "بدون اسم"))
    lines = [
        f"📦 الطلب #{order['id']} · <code>{html.escape(str(order['order_uuid'])[:8])}</code>",
        f"العميل: {customer} (<code>{order['telegram_id']}</code>)",
        f"الخدمة/الباقة: <code>{html.escape(str(order['service_id']))}</code> / {html.escape(str(order['item_ref']))}",
        f"القيمة: {_money_label(order['total_minor'], order['currency'])}",
        f"التاريخ: {_date_label(order['created_at'])}",
        f"الدفع: {PAYMENT_LABELS.get(order['payment_status'], 'غير معروف')}",
        f"التنفيذ: {FULFILLMENT_LABELS.get(order['fulfillment_status'], 'غير معروف')}",
        f"الإشعار: {NOTIFICATION_LABELS.get(order['notification_status'], 'غير معروف')}",
    ]
    if order.get("provider_status"):
        lines.append(f"حالة المزود: {html.escape(str(order['provider_status'])[:80])}")
    return "\n".join(lines)
