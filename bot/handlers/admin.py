import html

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from bot.config import get_settings
from bot.db.repositories import (
    get_admin_dashboard_stats,
    list_recent_users,
    set_user_active_status,
)
from bot.services.s7sh_client import S7SHClient, S7SHError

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
        "المتاح الآن: فحص الاتصال وقراءة ملف الربط.\n"
        "المراحل التالية: إدارة الكتالوج، مزامنة الأسعار، الطلبات، الإيداعات، التذاكر والتقارير.\n\n"
        "🔒 الشراء الحقيقي والدفع وتعديل الأرصدة مقفلة حتى اكتمال قاعدة البيانات وموافقة التفعيل."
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
    await message.answer("\\n".join(lines), parse_mode="HTML")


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
