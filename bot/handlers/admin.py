import html

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from datetime import datetime

from bot.config import get_settings
from bot.db.repositories import (
    get_admin_dashboard_stats,
    list_recent_users,
    list_recent_orders_admin,
    list_catalog_services,
    set_user_active_status,
    update_order_fulfillment_status,
    set_order_estimated_completion,
    list_notification_outbox,
    claim_notification_for_send,
    finish_notification_attempt,
    retry_definitely_failed_notification,
    confirm_notification_delivered,
    list_deposit_requests_admin,
    get_deposit_request_admin,
    get_deposit_admin_detail,
    approve_deposit_request,
    reject_deposit_request,
    set_deposit_exchange_rate,
    get_wallet_ledger_reconciliation,
)
from bot.services.s7sh_client import S7SHClient, S7SHError
from bot.handlers.menu import _fetch_catalog, is_catalog_service_visible
from bot.handlers.order_views import admin_order_card
from bot.services.deposit_rules import PAYMENT_METHODS, format_usd_minor, parse_usd_minor

router = Router()


@router.message(Command("admin"))
async def admin_handler(message: Message) -> None:
    settings = get_settings()
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return

    key = settings.s7sh_api_key.get_secret_value() if settings.s7sh_api_key else ""
    status = "غير مضبوط"
    balance = "—"
    if key:
        secret = settings.s7sh_hmac_secret.get_secret_value() if settings.s7sh_hmac_secret else None
        try:
            profile = await S7SHClient(settings.s7sh_base_url, key, secret).get_profile()
            status = str(profile.get("state", "متصل"))
            balance = f"{profile.get('balance', '—')} {profile.get('currency', '')}"
        except S7SHError as exc:
            status = f"خطأ اتصال: {exc}"

    dashboard = "📊 إحصائيات قاعدة البيانات: غير مهيأة"
    if settings.database_url:
        try:
            stats = await get_admin_dashboard_stats()
            dashboard = (
                "📊 إحصائيات CR7-DZ (قراءة فقط)\n"
                f"👥 المستخدمون المسجلون: {stats['users']}\n"
                f"🧩 الخدمات المخزنة: {stats['services']}\n"
                f"📦 سجلات الطلبات: {stats['orders']}"
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Admin dashboard stats query failed")
            dashboard = "📊 تعذر قراءة إحصائيات قاعدة البيانات."

    await message.answer(
        "🛡️ لوحة إدارة CR7-DZ\n\n"
        f"{dashboard}\n\n"
        "🟢 البوت: يعمل\n"
        f"🔌 S7SH: {status}\n"
        f"💰 رصيد حساب الربط: {balance}\n\n"
        "الأوامر الإدارية: /users و /ban و /unban و /catalog و /sync_catalog و /orders.\n"
        "إدارة التنفيذ: /order_process و /order_complete و /order_reject و /order_eta.\n"
        "الإشعارات: /notifications و /notification_send و /notification_retry و /notification_confirm.\n"
        "الإيداعات: /deposits و /deposit_detail و /deposit_receipt و /deposit_approve و /deposit_reject و /deposit_rate.\n"\n        "المحافظ: /wallet_audit (مطابقة قراءة فقط مع دفتر الحركات).\n\n"
        "🔒 الشراء والخصم والاسترداد والدفع الآلي مقفلة. اعتماد الإيداع اليدوي متاح بعد تحقق الإدارة فقط."
    )




def _parse_target_telegram_id(raw: str) -> int | None:
    value = raw.strip()
    return int(value) if value.isdecimal() and int(value) > 0 else None


def _is_admin(message: Message) -> bool:
    settings = get_settings()
    return message.from_user is not None and message.from_user.id in settings.admin_id_set


@router.message(Command("users"))
async def users_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    settings = get_settings()
    if not settings.database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        users = await list_recent_users(10)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin user listing failed")
        await message.answer("تعذر جلب قائمة المستخدمين الآن.")
        return
    if not users:
        await message.answer("لا يوجد مستخدمون مسجلون حتى الآن.")
        return
    lines = ["👥 آخر المستخدمين المسجلين:"]
    for user in users:
        name = html.escape(str(user["first_name"] or user["username"] or "بدون اسم"))
        state = "نشط" if user["is_active"] else "محظور"
        role = " · إدارة" if user["is_admin"] else ""
        lines.append(f"• {name} — <code>{user['telegram_id']}</code> — {state}{role}")
    await message.answer("\n".join(lines), parse_mode="HTML")


async def _change_user_status(message: Message, command: CommandObject, is_active: bool) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    settings = get_settings()
    if not settings.database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    target_id = _parse_target_telegram_id(command.args or "")
    if target_id is None:
        await message.answer("استخدم الأمر متبوعًا بمعرّف Telegram رقمي موجب. مثال: /ban 123456789")
        return
    actor_id = message.from_user.id
    try:
        result = await set_user_active_status(
            target_telegram_id=target_id,
            actor_telegram_id=actor_id,
            is_active=is_active,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin user status update failed")
        await message.answer("تعذر تحديث حالة المستخدم. لم يتم تأكيد أي تغيير.")
        return

    messages = {
        "updated": "تم تحديث حالة المستخدم بنجاح.",
        "not_found": "لم يتم العثور على هذا المستخدم.",
        "admin_protected": "لا يمكن حظر أو إلغاء تفعيل حساب إداري.",
        "self_protected": "لا يمكنك تغيير حالة حسابك من هذا الأمر.",
        "unchanged": "حالة المستخدم مطابقة بالفعل للطلب.",
    }
    await message.answer(messages[result])


@router.message(Command("ban"))
async def ban_handler(message: Message, command: CommandObject) -> None:
    await _change_user_status(message, command, False)


@router.message(Command("unban"))
async def unban_handler(message: Message, command: CommandObject) -> None:
    await _change_user_status(message, command, True)



@router.message(Command("catalog"))
async def admin_catalog_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد. لا توجد نسخة كتالوج محلية للعرض.")
        return
    try:
        services = await list_catalog_services(20)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin catalog listing failed")
        await message.answer("تعذر قراءة كتالوج قاعدة البيانات.")
        return
    if not services:
        await message.answer("الكتالوج المحلي فارغ. استخدم /sync_catalog لمزامنة الخدمات من S7SH.")
        return
    lines = ["🧩 كتالوج الخدمات المحلي — آخر 20 خدمة:"]
    for item in services:
        name = html.escape(str(item["name"])[:80])
        service_id = html.escape(str(item["id"]))
        available = "متاحة" if item["is_available"] else "غير متاحة"
        orderable = "طلب آلي مسموح" if item["api_orderable"] else "الطلب الآلي مغلق"
        lines.append(f"• {name} (<code>{service_id}</code>) — {available}، {orderable}")
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("sync_catalog"))
async def admin_sync_catalog_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    settings = get_settings()
    if not settings.database_url:
        await message.answer("يلزم إعداد PostgreSQL قبل مزامنة الكتالوج.")
        return
    if not settings.s7sh_api_key:
        await message.answer("لم يتم إعداد S7SH_API_KEY بعد.")
        return
    await message.answer("⏳ جارٍ جلب صفحات الكتالوج من S7SH وحفظ نسخة محلية للقراءة فقط...")
    try:
        services = await _fetch_catalog()
    except (S7SHError, RuntimeError) as exc:
        await message.answer(f"فشلت مزامنة الكتالوج: {html.escape(str(exc)[:300])}")
        return
    visible_count = sum(1 for item in services if is_catalog_service_visible(item))
    await message.answer(
        "✅ اكتملت مزامنة الكتالوج.\n"
        f"الخدمات المستلمة: {len(services)}\n"
        f"المتاحة للعرض والطلب الآلي حسب API: {visible_count}\n"
        "لم يتم إنشاء أي طلب أو خصم أي رصيد."
    )



@router.message(Command("orders"))
async def admin_orders_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        orders = await list_recent_orders_admin(20)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin order history query failed")
        await message.answer("تعذر جلب سجل الطلبات الآن.")
        return
    if not orders:
        await message.answer("📦 لا توجد طلبات مسجلة حتى الآن.")
        return
    await message.answer(
        "🛡️ آخر الطلبات — عرض للقراءة فقط. حالات الدفع والتنفيذ والإشعار مستقلة.\n\n"
        + "\n\n".join(admin_order_card(order) for order in orders),
        parse_mode="HTML",
    )

def _parse_order_id(raw: str) -> int | None:
    value = raw.strip()
    return int(value) if value.isdecimal() and int(value) > 0 else None


async def _fulfillment_action(
    message: Message, command: CommandObject, target_status: str
) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return

    raw = (command.args or "").strip()
    parts = raw.split(maxsplit=1)
    order_id = _parse_order_id(parts[0]) if parts else None
    if order_id is None:
        await message.answer("استخدم رقم الطلب. مثال: /order_process 12")
        return
    reason = parts[1].strip() if len(parts) > 1 else None
    if target_status == "rejected" and not reason:
        await message.answer("يجب كتابة سبب الرفض. مثال: /order_reject 12 تعذر تنفيذ الطلب")
        return
    try:
        result = await update_order_fulfillment_status(
            order_id=order_id,
            actor_telegram_id=message.from_user.id,
            target_status=target_status,
            rejection_reason=reason,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin fulfillment update failed")
        await message.answer("تعذر تحديث حالة التنفيذ. لم يتم تأكيد أي تغيير.")
        return

    responses = {
        "updated": "✅ تم تحديث حالة التنفيذ وتسجيل الإجراء في سجل التدقيق. لم يتغير الدفع أو الرصيد.",
        "not_found": "لم يتم العثور على رقم الطلب.",
        "invalid_transition": "لا يسمح انتقال الحالة الحالي بهذا الإجراء. راجع /orders أولًا.",
        "reason_required": "سبب الرفض مطلوب.",
        "reason_too_long": "سبب الرفض طويل جدًا؛ الحد الأقصى 1000 حرف.",
    }
    await message.answer(responses.get(result, "تعذر تنفيذ الإجراء."))


@router.message(Command("order_process"))
async def order_process_handler(message: Message, command: CommandObject) -> None:
    await _fulfillment_action(message, command, "processing")


@router.message(Command("order_complete"))
async def order_complete_handler(message: Message, command: CommandObject) -> None:
    await _fulfillment_action(message, command, "completed")


@router.message(Command("order_reject"))
async def order_reject_handler(message: Message, command: CommandObject) -> None:
    await _fulfillment_action(message, command, "rejected")


@router.message(Command("order_eta"))
async def order_eta_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return

    parts = (command.args or "").strip().split(maxsplit=1)
    order_id = _parse_order_id(parts[0]) if parts else None
    if order_id is None or len(parts) != 2:
        await message.answer(
            "استخدم: /order_eta رقم_الطلب YYYY-MM-DDTHH:MM:SS+01:00\n"
            "مثال: /order_eta 12 2026-12-07T18:00:00+01:00"
        )
        return
    try:
        eta = datetime.fromisoformat(parts[1].replace("Z", "+00:00"))
    except ValueError:
        await message.answer("صيغة التاريخ غير صحيحة. استخدم ISO 8601 مع المنطقة الزمنية.")
        return
    if eta.tzinfo is None or eta.utcoffset() is None:
        await message.answer("يجب تحديد المنطقة الزمنية، مثل +01:00 للجزائر.")
        return
    try:
        result = await set_order_estimated_completion(
            order_id=order_id,
            actor_telegram_id=message.from_user.id,
            estimated_completion_at=eta,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin order ETA update failed")
        await message.answer("تعذر حفظ الوقت المتوقع. لم يتم تأكيد أي تغيير.")
        return

    responses = {
        "updated": "✅ تم حفظ الوقت المتوقع وتسجيله في سجل التدقيق.",
        "not_found": "لم يتم العثور على رقم الطلب.",
        "terminal_order": "لا يمكن تعديل الوقت المتوقع لطلب مكتمل أو مرفوض.",
        "must_be_future": "يجب أن يكون الوقت المتوقع في المستقبل.",
        "timezone_required": "يجب تحديد المنطقة الزمنية.",
    }
    await message.answer(responses.get(result, "تعذر تحديث الوقت المتوقع."))

@router.message(Command("notifications"))
async def notifications_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        items = await list_notification_outbox(20)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin notification outbox listing failed")
        await message.answer("تعذر قراءة قائمة الإشعارات.")
        return
    if not items:
        await message.answer("📭 لا توجد إشعارات مسجلة.")
        return

    labels = {
        "pending": "بانتظار الإرسال",
        "sending": "بدأ الإرسال — لا تعاود الإرسال",
        "sent": "تم الإرسال",
        "failed": "فشل مؤكد — يمكن إعادة المحاولة",
        "unknown": "نتيجة غير مؤكدة — تحقق قبل أي إجراء",
    }
    lines = ["📨 سجل الإشعارات (آخر 20):"]
    for item in items:
        lines.append(
            f"#{item['id']} · " + (f"الطلب #{item['order_id']}" if item.get("order_id") is not None else f"الإيداع #{item['deposit_id']}") + " · "
            f"<code>{item['recipient_telegram_id']}</code> · "
            f"{labels.get(item['status'], item['status'])} · "
            f"المحاولات: {item['attempts']}"
        )
        if item["last_error"]:
            lines.append(f"الخطأ: {html.escape(str(item['last_error'])[:180])}")
    lines.append(
        "الأوامر: /notification_send ID للإرسال، /notification_retry ID لإعادة محاولة "
        "الفشل المؤكد، /notification_confirm ID لتأكيد وصول نتيجة غير مؤكدة بعد التحقق اليدوي."
    )
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("notification_send"))
async def notification_send_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    notification_id = _parse_order_id(command.args or "")
    if notification_id is None:
        await message.answer("استخدم: /notification_send رقم_الإشعار")
        return
    try:
        item = await claim_notification_for_send(
            notification_id=notification_id,
            actor_telegram_id=message.from_user.id,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Notification claim failed")
        await message.answer("تعذر حجز الإشعار للإرسال.")
        return
    if isinstance(item, str):
        await message.answer(
            "الإشعار غير متاح للإرسال: " + item.replace("not_pending:", "الحالة الحالية: ")
        )
        return

    try:
        sent_message = await message.bot.send_message(
            chat_id=item["recipient_telegram_id"],
            text=item["message_text"],
        )
    except (TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter) as exc:
        try:
            await finish_notification_attempt(
                notification_id=notification_id,
                actor_telegram_id=message.from_user.id,
                outcome="failed",
                error=str(exc),
            )
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Failed to persist definite notification rejection")
            await message.answer(
                "رفض Telegram الرسالة، لكن تعذر حفظ النتيجة. افحص /notifications قبل أي إعادة محاولة."
            )
            return
        await message.answer(
            "تعذر إرسال الإشعار ورفضه Telegram بشكل صريح. يمكنك مراجعة السبب ثم استخدام "
            f"/notification_retry {notification_id}."
        )
        return
    except Exception as exc:
        import logging
        logging.getLogger(__name__).exception("Notification delivery outcome is ambiguous")
        try:
            await finish_notification_attempt(
                notification_id=notification_id,
                actor_telegram_id=message.from_user.id,
                outcome="unknown",
                error=str(exc),
            )
        except Exception:
            logging.getLogger(__name__).exception("Failed to persist ambiguous notification outcome")
        await message.answer(
            "⚠️ نتيجة الإرسال غير مؤكدة. لا تعاود الإرسال تلقائيًا. تحقق من محادثة العميل "
            f"ثم استخدم /notification_confirm {notification_id} إذا تأكد وصولها."
        )
        return

    try:
        result = await finish_notification_attempt(
            notification_id=notification_id,
            actor_telegram_id=message.from_user.id,
            outcome="sent",
            telegram_message_id=sent_message.message_id,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Telegram accepted notification but persistence failed")
        await message.answer(
            "⚠️ أرسل Telegram الرسالة، لكن تعذر حفظ تأكيد الإرسال. لا تعاود إرسالها؛ "
            "تحقق من العميل ثم راجع سجل الإشعارات."
        )
        return
    if result == "updated":
        await message.answer("✅ أرسل Telegram الإشعار وسُجلت نتيجة الإرسال.")
    else:
        await message.answer("أُرسلت الرسالة لكن تعذر تحديث سجلها؛ لا تعاود إرسالها.")


@router.message(Command("notification_retry"))
async def notification_retry_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    notification_id = _parse_order_id(command.args or "")
    if notification_id is None:
        await message.answer("استخدم: /notification_retry رقم_الإشعار")
        return
    try:
        result = await retry_definitely_failed_notification(
            notification_id=notification_id,
            actor_telegram_id=message.from_user.id,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Notification retry queueing failed")
        await message.answer("تعذر إعادة إدراج الإشعار.")
        return
    if result == "updated":
        await message.answer(
            "تمت إعادة إدراج الإشعار بعد رفض Telegram السابق بشكل صريح. "
            f"نفّذ /notification_send {notification_id} لإعادة المحاولة."
        )
    elif result.startswith("not_retryable:"):
        await message.answer(
            "لا يمكن إعادة محاولة هذه الحالة. لا تعاود إرسال الحالات غير المؤكدة أو قيد الإرسال."
        )
    else:
        await message.answer("لم يتم العثور على الإشعار." if result == "not_found" else "تعذر إعادة المحاولة.")


@router.message(Command("notification_confirm"))
async def notification_confirm_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    notification_id = _parse_order_id(command.args or "")
    if notification_id is None:
        await message.answer("استخدم: /notification_confirm رقم_الإشعار")
        return
    try:
        result = await confirm_notification_delivered(
            notification_id=notification_id,
            actor_telegram_id=message.from_user.id,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Notification delivery confirmation failed")
        await message.answer("تعذر حفظ تأكيد وصول الإشعار.")
        return
    if result == "updated":
        await message.answer("تم تسجيل تأكيد وصول الإشعار بناءً على تحققك اليدوي.")
    elif result.startswith("not_confirmable:"):
        await message.answer("هذه الحالة لا تقبل التأكيد اليدوي.")
    else:
        await message.answer("لم يتم العثور على الإشعار." if result == "not_found" else "تعذر التأكيد.")

@router.message(Command("wallet_audit"))
async def wallet_audit_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        report = await get_wallet_ledger_reconciliation()
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Wallet ledger reconciliation failed")
        await message.answer("تعذر إجراء مطابقة المحافظ ودفتر الحركات.")
        return

    lines = [
        "🔎 مطابقة المحافظ مع دفتر الحركات (قراءة فقط)",
        f"عدد المحافظ: {report['wallet_count']}",
        f"عدد حالات الاختلاف: {report['mismatch_count']}",
    ]
    if not report["mismatches"]:
        lines.append("✅ جميع أرصدة USD تطابق مجموع دفتر الحركات، ولا توجد عملات مخالفة.")
    else:
        labels = {
            "wallet_currency_not_usd": "عملة المحفظة ليست USD",
            "balance_differs_from_ledger": "الرصيد لا يطابق مجموع دفتر الحركات",
            "negative_wallet_amount": "قيمة سالبة في المحفظة",
            "ledger_currency_mismatch": "عملة قيد في الدفتر لا تطابق USD",
        }
        for item in report["mismatches"][:10]:
            reasons = "، ".join(labels.get(reason, reason) for reason in item["reasons"])
            lines.append(
                f"المحفظة #{item['wallet_id']} · Telegram {item['telegram_id']}\n"
                f"الرصيد: {format_usd_minor(item['balance_minor'])} · "
                f"الدفتر: {format_usd_minor(item['ledger_total_minor'])}\n"
                f"المحجوز: {format_usd_minor(item['held_minor'])}\n"
                f"الملاحظات: {reasons}"
            )
        if report["mismatch_count"] > 10:
            lines.append("تم عرض أول 10 حالات فقط؛ التقرير الكامل محدود بأول 50 حالة.")
        lines.append("⚠️ لا تُجرِ أي تعديل يدوي. افحص القيود وسجل التدقيق قبل أي معالجة.")
    await message.answer("\n\n".join(lines))


@router.message(Command("deposits"))
async def deposits_handler(message: Message) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        items = await list_deposit_requests_admin(30)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Admin deposit listing failed")
        await message.answer("تعذر قراءة طلبات الشحن.")
        return
    if not items:
        await message.answer("لا توجد طلبات شحن مسجلة.")
        return
    labels = {
        "awaiting_receipt": "بانتظار الإيصال",
        "awaiting_admin": "بانتظار المراجعة",
        "approved": "مقبول",
        "rejected": "مرفوض",
    }
    lines = ["💳 طلبات الشحن (آخر 30):"]
    for item in items:
        customer = html.escape(str(item["first_name"] or item["username"] or "عميل"))
        method = PAYMENT_METHODS.get(item["payment_method"], item["payment_method"])
        lines.append(
            f"#{item['id']} · {customer} · <code>{item['telegram_id']}</code>\n"
            f"{item['amount_dzd']:,} DZD عبر {method} · "
            f"السعر {item['exchange_rate']} · "
            f"المستحق {format_usd_minor(item['approved_credit_minor'] or item['quoted_credit_minor'])}\n"
            f"الحالة: {labels.get(item['status'], item['status'])}"
        )
        notification_parts = [
            f"بانتظار: {item['notification_pending']}",
            f"قيد الإرسال: {item['notification_sending']}",
            f"مرسل: {item['notification_sent']}",
            f"فشل مؤكد: {item['notification_failed']}",
            f"غير مؤكد: {item['notification_unknown']}",
        ]
        notification_state = "لا توجد إشعارات" if not item["notification_total"] else " · ".join(notification_parts)
        lines.append(f"الإشعارات: {notification_state}")
        if item["transaction_reference"]:
            lines.append(f"مرجع العملية: {html.escape(item['transaction_reference'][:120])}")
        if item["receipt_file_id"]:
            lines.append(f"الإيصال: /deposit_receipt {item['id']}")
    lines.append(
        "تفاصيل: /deposit_detail ID · اعتماد: /deposit_approve ID [USD] · رفض: /deposit_reject ID السبب · "
        "السعر: /deposit_rate DZD_PER_USD"
    )
    await message.answer("\n\n".join(lines), parse_mode="HTML")



@router.message(Command("deposit_detail"))
async def deposit_detail_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    deposit_id = _parse_order_id(command.args or "")
    if deposit_id is None:
        await message.answer("استخدم: /deposit_detail رقم_الطلب")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        item = await get_deposit_admin_detail(deposit_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit detail lookup failed")
        await message.answer("تعذر قراءة تفاصيل طلب الشحن.")
        return
    if item is None:
        await message.answer("لم يتم العثور على طلب الشحن.")
        return

    method = PAYMENT_METHODS.get(item["payment_method"], item["payment_method"])
    labels = {
        "awaiting_receipt": "بانتظار الإيصال",
        "awaiting_admin": "بانتظار مراجعة الإدارة",
        "approved": "معتمد",
        "rejected": "مرفوض",
    }
    lines = [
        f"🔎 تفاصيل طلب الشحن #{item['id']}",
        f"العميل: {html.escape(str(item['first_name'] or item['username'] or 'عميل'))} · <code>{item['telegram_id']}</code>",
        f"الطريقة: {html.escape(method)}",
        f"المبلغ: {item['amount_dzd']:,} DZD",
        f"سعر الصرف المحفوظ: {html.escape(str(item['exchange_rate']))} DZD/USD",
        f"القيمة المحسوبة: {format_usd_minor(item['quoted_credit_minor'])}",
        f"القيمة المعتمدة: {format_usd_minor(item['approved_credit_minor']) if item['approved_credit_minor'] else '—'}",
        f"حالة الإيداع: {labels.get(item['status'], item['status'])}",
        f"الإيصال: {'مرفق — /deposit_receipt ' + str(item['id']) if item['has_receipt'] else 'غير مرفق'}",
        f"مرجع العملية: {html.escape(str(item['transaction_reference'] or '—'))}",
    ]
    if item["rejection_reason"]:
        lines.append(f"سبب الرفض: {html.escape(str(item['rejection_reason'])[:500])}")
    if item["reviewed_by_telegram_id"]:
        lines.append(f"راجع الطلب المسؤول: <code>{item['reviewed_by_telegram_id']}</code>")

    lines.append("\n📨 سجل الإشعارات:")
    if not item["notifications"]:
        lines.append("لا توجد إشعارات مرتبطة بهذا الطلب.")
    else:
        status_labels = {
            "pending": "بانتظار الإرسال",
            "sending": "قيد الإرسال",
            "sent": "تم الإرسال",
            "failed": "فشل مؤكد",
            "unknown": "النتيجة غير مؤكدة",
        }
        for notice in item["notifications"]:
            lines.append(
                f"#{notice['id']} إلى <code>{notice['recipient_telegram_id']}</code> · "
                f"{status_labels.get(notice['status'], notice['status'])} · "
                f"المحاولات: {notice['attempts']}"
            )
            if notice["last_error"]:
                lines.append(f"السبب: {html.escape(str(notice['last_error'])[:180])}")
            if notice["status"] == "pending":
                lines.append(f"إرسال يدوي: /notification_send {notice['id']}")
            elif notice["status"] == "failed":
                lines.append(f"إعادة محاولة بعد مراجعة الرفض: /notification_retry {notice['id']}")
            elif notice["status"] in {"sending", "unknown"}:
                lines.append(
                    f"لا تعاود الإرسال؛ تحقق يدويًا ثم /notification_confirm {notice['id']}"
                )

    lines.append("\n🧾 سجل التدقيق:")
    if not item["audit"]:
        lines.append("لا توجد أحداث تدقيق مسجلة.")
    else:
        for entry in item["audit"]:
            actor = str(entry["actor_telegram_id"]) if entry["actor_telegram_id"] else "النظام/العميل"
            lines.append(
                f"{html.escape(str(entry['action']))} · المسؤول/المنفذ: "
                f"<code>{html.escape(actor)}</code> · {entry['created_at']}"
            )
    await message.answer("\n".join(lines), parse_mode="HTML")


@router.message(Command("deposit_receipt"))
async def deposit_receipt_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    deposit_id = _parse_order_id(command.args or "")
    if deposit_id is None:
        await message.answer("استخدم: /deposit_receipt رقم_الطلب")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        item = await get_deposit_request_admin(deposit_id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit receipt lookup failed")
        await message.answer("تعذر جلب الإيصال.")
        return
    if item is None:
        await message.answer("لم يتم العثور على طلب الشحن.")
        return
    if not item["receipt_file_id"]:
        await message.answer("هذا الطلب لا يحتوي على صورة إيصال؛ راجع مرجع العملية إن وجد.")
        return
    caption = (
        f"إيصال طلب الشحن #{deposit_id}\n"
        f"العميل: {item['telegram_id']}\n"
        f"المبلغ المعلن: {item['amount_dzd']} DZD"
    )
    await message.answer_photo(item["receipt_file_id"], caption=caption)


@router.message(Command("deposit_approve"))
async def deposit_approve_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    parts = (command.args or "").strip().split(maxsplit=1)
    deposit_id = _parse_order_id(parts[0]) if parts else None
    if deposit_id is None:
        await message.answer("استخدم: /deposit_approve ID [USD]\nمثال: /deposit_approve 15 4.00")
        return
    credit = None
    if len(parts) == 2:
        credit = parse_usd_minor(parts[1])
        if credit is None:
            await message.answer("مبلغ USD يجب أن يكون موجبًا وبحد أقصى منزلتين عشريتين وضمن حدود النظام.")
            return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        result = await approve_deposit_request(
            deposit_id=deposit_id,
            actor_telegram_id=message.from_user.id,
            approved_credit_minor=credit,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit approval failed")
        await message.answer("تعذر اعتماد الشحن. لم يتم تأكيد أي إضافة للرصيد.")
        return
    if result == "approved":
        amount_text = format_usd_minor(credit) if credit is not None else "القيمة المحسوبة المحفوظة"
        await message.answer(
            f"✅ تمت الموافقة على طلب الشحن #{deposit_id} وإضافة {amount_text} إلى المحفظة بالدولار. "
            "تم تسجيل الحركة المالية مرة واحدة في دفتر الحركات وسجل التدقيق."
        )
    elif result.startswith("not_approvable:"):
        await message.answer("الطلب غير قابل للاعتماد في حالته الحالية؛ لا توجد إضافة جديدة.")
    else:
        responses = {
            "not_found": "لم يتم العثور على الطلب.",
            "wallet_not_found": "محفظة العميل غير موجودة؛ لم تتم الإضافة.",
            "wallet_currency_mismatch": "عملة محفظة العميل ليست USD؛ أوقفنا الاعتماد.",
            "wallet_balance_overflow": "الرصيد الناتج يتجاوز الحد الآمن؛ لم تتم الإضافة.",
            "already_credited": "توجد حركة مالية بهذا المرجع؛ منعنا إضافة مكررة.",
            "invalid_credit": "مبلغ الاعتماد غير صالح.",
        }
        await message.answer(responses.get(result, "تعذر اعتماد الطلب."))


@router.message(Command("deposit_reject"))
async def deposit_reject_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    parts = (command.args or "").strip().split(maxsplit=1)
    deposit_id = _parse_order_id(parts[0]) if parts else None
    reason = parts[1].strip() if len(parts) > 1 else ""
    if deposit_id is None or not reason:
        await message.answer("استخدم: /deposit_reject ID السبب")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        result = await reject_deposit_request(
            deposit_id=deposit_id,
            actor_telegram_id=message.from_user.id,
            reason=reason,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit rejection failed")
        await message.answer("تعذر رفض الطلب.")
        return
    if result == "rejected":
        await message.answer(f"تم رفض طلب الشحن #{deposit_id} وتسجيل السبب في سجل التدقيق. لم يتغير الرصيد.")
    elif result.startswith("not_rejectable:"):
        await message.answer("الطلب غير قابل للرفض في حالته الحالية.")
    elif result == "reason_too_long":
        await message.answer("سبب الرفض يجب ألا يتجاوز 1000 حرف.")
    else:
        await message.answer("لم يتم العثور على الطلب." if result == "not_found" else "تعذر رفض الطلب.")


@router.message(Command("deposit_rate"))
async def deposit_rate_handler(message: Message, command: CommandObject) -> None:
    if not _is_admin(message):
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return
    value = (command.args or "").strip()
    if not value:
        await message.answer("استخدم: /deposit_rate 250")
        return
    if not get_settings().database_url:
        await message.answer("قاعدة البيانات غير مهيأة بعد.")
        return
    try:
        rate = await set_deposit_exchange_rate(
            rate=value,
            actor_telegram_id=message.from_user.id,
        )
    except ValueError as exc:
        await message.answer(str(exc))
        return
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit exchange rate update failed")
        await message.answer("تعذر تحديث سعر الصرف.")
        return
    await message.answer(
        f"✅ تم تحديث سعر الصرف إلى 1 USD = {rate} DZD. "
        "سيُحفظ هذا السعر داخل كل طلب شحن جديد، ولن يتغير سعر الطلبات السابقة."
    )

