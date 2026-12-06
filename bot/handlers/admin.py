from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.config import get_settings
from bot.db.repositories import get_admin_dashboard_stats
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
