from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from bot.config import get_settings
from bot.keyboards.catalog import service_keyboard
from bot.services.s7sh_client import S7SHClient, S7SHError

router = Router()


def _client() -> S7SHClient | None:
    settings = get_settings()
    key = settings.s7sh_api_key.get_secret_value() if settings.s7sh_api_key else ""
    secret = settings.s7sh_hmac_secret.get_secret_value() if settings.s7sh_hmac_secret else None
    if not key:
        return None
    return S7SHClient(settings.s7sh_base_url, key, secret)


@router.message(F.text == "🛍️ الخدمات")
async def services_handler(message: Message) -> None:
    client = _client()
    if client is None:
        await message.answer("⚙️ لم يتم إعداد مفتاح S7SH بعد. أضفه في متغيرات Railway باسم S7SH_API_KEY.")
        return
    await message.answer("⏳ جارٍ جلب جميع صفحات الخدمات المنشورة من S7SH...")
    try:
        services = await client.list_all_services()
    except S7SHError as exc:
        await message.answer(f"تعذر جلب الخدمات من S7SH: {exc}")
        return

    visible = [
        item for item in services
        if isinstance(item, dict)
        and item.get("is_available") is not False
        and item.get("api_orderable") is not False
    ]
    if not visible:
        await message.answer("لا توجد خدمات منشورة وقابلة للطلب الآلي لهذا الحساب حاليًا.")
        return

    keyboard = service_keyboard(visible[:80])
    await message.answer(
        f"🛍️ كتالوج S7SH\n"
        f"تم جلب {len(services)} خدمة، والمتاح للطلب الآلي {len(visible)} خدمة.\n"
        "اختر خدمة لعرض تفاصيلها. الأسعار النهائية تُراجع عبر /quote قبل أي شراء.",
        reply_markup=keyboard,
    )


@router.callback_query(F.data.startswith("svc:"))
async def service_detail_handler(callback: CallbackQuery) -> None:
    client = _client()
    if client is None:
        await callback.answer("الربط غير مضبوط.", show_alert=True)
        return
    service_id = callback.data.removeprefix("svc:")
    try:
        services = await client.list_all_services()
    except S7SHError:
        await callback.answer("تعذر تحديث الكتالوج الآن.", show_alert=True)
        return

    service = next(
        (item for item in services if isinstance(item, dict) and str(item.get("id")) == service_id),
        None,
    )
    if service is None:
        await callback.answer("الخدمة لم تعد موجودة في كتالوج حسابك.", show_alert=True)
        return

    name = str(service.get("name") or service.get("title") or f"خدمة #{service_id}")
    description = str(service.get("description") or "لا يوجد وصف متاح.")
    packages = service.get("packages")
    package_count = len(packages) if isinstance(packages, list) else None
    lines = [
        f"📦 {name}",
        f"معرّف الخدمة: {service_id}",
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
    client = _client()
    if client is None:
        await message.answer("لم يتم ربط حساب S7SH بعد. حسابك المحلي سيظهر بعد إعداد التخزين الدائم.")
        return
    try:
        profile = await client.get_profile()
    except S7SHError as exc:
        await message.answer(f"تعذر قراءة حساب S7SH: {exc}")
        return
    await message.answer(
        "👤 ملف حساب الربط S7SH\n"
        f"الحالة: {profile.get('state', 'غير معروف')}\n"
        f"الرصيد المتاح: {profile.get('balance', '—')} {profile.get('currency', '')}\n"
        f"الرصيد المحجوز: {profile.get('held_minor', '—')} (بوحدة minor)\n"
        "هذا رصيد حساب الربط لدى S7SH، وليس محفظة العميل داخل CR7-DZ."
    )


@router.message(F.text == "💳 شحن الرصيد")
async def deposit_handler(message: Message) -> None:
    await message.answer(
        "💳 شحن رصيد CR7-DZ\n"
        "ستظهر هنا وسائل الدفع الجزائرية بعد إعداد التحقق والإدارة. "
        "لا ترسل أموالًا الآن؛ لا توجد بوابة دفع مفعّلة بعد."
    )


@router.message(F.text == "📦 طلباتي")
async def orders_handler(message: Message) -> None:
    await message.answer("📦 سجل الطلبات سيُفعّل بعد إعداد قاعدة البيانات. لا توجد طلبات فعلية مستوردة.")


@router.message(F.text == "📞 الدعم")
async def support_handler(message: Message) -> None:
    await message.answer("📞 دعم CR7-DZ: تواصل مع الإدارة عبر قناة الدعم التي ستُضبط في إعدادات البوت.")
