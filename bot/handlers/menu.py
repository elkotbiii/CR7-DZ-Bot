from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from bot.config import get_settings
from bot.db.repositories import get_wallet_snapshot, list_orders_for_telegram_user, sync_catalog_services
from bot.keyboards.catalog import service_keyboard
from bot.services.s7sh_client import S7SHClient, S7SHError
from bot.handlers.order_views import customer_order_card

router = Router()


def is_catalog_service_visible(item: object) -> bool:
    """Only publish services explicitly enabled for API ordering."""
    return (
        isinstance(item, dict)
        and item.get("is_available") is True
        and item.get("api_orderable") is True
    )


def _client() -> S7SHClient | None:
    settings = get_settings()
    key = settings.s7sh_api_key.get_secret_value() if settings.s7sh_api_key else ""
    secret = settings.s7sh_hmac_secret.get_secret_value() if settings.s7sh_hmac_secret else None
    if not key:
        return None
    return S7SHClient(settings.s7sh_base_url, key, secret)


async def _fetch_catalog():
    client = _client()
    if client is None:
        raise RuntimeError("S7SH API key is not configured")
    services = await client.list_all_services()
    settings = get_settings()
    if settings.database_url:
        try:
            await sync_catalog_services(services)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Catalog sync failed")
    return services


@router.message(F.text == "🛍️ الخدمات")
async def services_handler(message: Message) -> None:
    if _client() is None:
        await message.answer("⚙️ لم يتم إعداد مفتاح S7SH بعد. أضفه في متغيرات Railway باسم S7SH_API_KEY.")
        return
    await message.answer("⏳ جارٍ جلب جميع صفحات الخدمات المنشورة من S7SH...")
    try:
        services = await _fetch_catalog()
    except (S7SHError, RuntimeError) as exc:
        await message.answer(f"تعذر جلب الخدمات من S7SH: {exc}")
        return

    visible = [item for item in services if is_catalog_service_visible(item)]
    if not visible:
        await message.answer("لا توجد خدمات منشورة وقابلة للطلب الآلي لهذا الحساب حاليًا.")
        return

    await message.answer(
        f"🛍️ كتالوج S7SH\nتم جلب {len(services)} خدمة، والمتاح للطلب الآلي {len(visible)} خدمة.\n"
        "اختر خدمة لعرض تفاصيلها. الأسعار النهائية تُراجع عبر /quote قبل أي شراء.",
        reply_markup=service_keyboard(visible[:80]),
    )


@router.callback_query(F.data.startswith("svc:"))
async def service_detail_handler(callback: CallbackQuery) -> None:
    try:
        services = await _fetch_catalog()
    except (S7SHError, RuntimeError):
        await callback.answer("تعذر تحديث الكتالوج الآن.", show_alert=True)
        return

    service_id = callback.data.removeprefix("svc:")
    service = next((item for item in services if isinstance(item, dict)
                    and str(item.get("id")) == service_id), None)
    if service is None:
        await callback.answer("الخدمة لم تعد موجودة في كتالوج حسابك.", show_alert=True)
        return

    name = str(service.get("name") or service.get("title") or f"خدمة #{service_id}")
    description = str(service.get("description") or "لا يوجد وصف متاح.")
    packages = service.get("packages")
    package_count = len(packages) if isinstance(packages, list) else None
    lines = [
        f"📦 {name}", f"معرّف الخدمة: {service_id}",
        f"الحالة: {'متاحة' if service.get('is_available') is not False else 'غير متاحة'}",
        f"الطلب الآلي: {'مسموح' if service.get('api_orderable') is not False else 'غير مسموح'}",
        f"الوصف: {description[:900]}",
    ]
    if package_count is not None:
        lines.append(f"عدد الباقات المعادة من API: {package_count}")
    lines.append("🔒 الشراء ما زال مقفلاً؛ لا يتم إنشاء طلب أو خصم رصيد من هذا الزر.")
    await callback.message.answer("\n".join(lines))
    await callback.answer()


@router.message(F.text == "👤 حسابي")
async def account_handler(message: Message) -> None:
    settings = get_settings()
    user = message.from_user
    if user is None or not settings.database_url:
        await message.answer(
            "👤 حساب CR7-DZ المحلي غير متاح بعد. يلزم إعداد PostgreSQL ثم بدء البوت لتسجيل حسابك."
        )
        return

    try:
        wallet = await get_wallet_snapshot(user.id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to read local wallet snapshot")
        await message.answer("تعذر قراءة محفظتك الآن. حاول مرة أخرى لاحقًا.")
        return

    if wallet is None:
        await message.answer("لم يُسجّل حسابك في قاعدة البيانات بعد. أرسل /start ثم حاول مجددًا.")
        return

    balance_whole, balance_fraction = divmod(int(wallet["balance_minor"]), 100)
    held_whole, held_fraction = divmod(int(wallet["held_minor"]), 100)
    await message.answer(
        "👤 حسابك في CR7-DZ\n"
        f"💰 الرصيد المتاح: {balance_whole:,}.{balance_fraction:02d} {wallet['currency']}\n"
        f"🔒 الرصيد المحجوز: {held_whole:,}.{held_fraction:02d} {wallet['currency']}\n"
        "هذه محفظتك المحلية في CR7-DZ. لا يتم عرض رصيد حساب S7SH هنا."
    )

@router.message(F.text == "💳 شحن الرصيد")
async def deposit_handler(message: Message) -> None:
    await message.answer("💳 شحن رصيد CR7-DZ\nوسائل الدفع لم تُفعّل بعد؛ لا ترسل أموالًا الآن.")


@router.message(F.text == "📦 طلباتي")
async def orders_handler(message: Message) -> None:
    settings = get_settings()
    user = message.from_user
    if user is None or not settings.database_url:
        await message.answer("📦 سجل طلباتك غير متاح حاليًا؛ يلزم إعداد PostgreSQL.")
        return
    try:
        orders = await list_orders_for_telegram_user(user.id, 10)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Customer order history query failed")
        await message.answer("تعذر جلب طلباتك الآن. حاول مرة أخرى لاحقًا.")
        return
    if not orders:
        await message.answer("📦 لا توجد طلبات مسجلة لحسابك حتى الآن.")
        return
    cards = [customer_order_card(order) for order in orders]
    await message.answer(
        "📦 آخر طلباتك (كل حالة معروضة بشكل مستقل):\\n\\n" + "\\n\\n".join(cards),
        parse_mode="HTML",
    )


@router.message(F.text == "📞 الدعم")
async def support_handler(message: Message) -> None:
    await message.answer("📞 دعم CR7-DZ: تواصل مع الإدارة عبر قناة الدعم التي ستُضبط في إعدادات البوت.")
