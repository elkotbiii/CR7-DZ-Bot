from aiogram import F, Router
from aiogram.types import Message

from bot.config import get_settings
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
    await message.answer("⏳ جارٍ جلب الخدمات المنشورة من S7SH...")
    try:
        services = await client.list_all_services()
    except S7SHError as exc:
        await message.answer(f"تعذر جلب الخدمات من S7SH: {exc}")
        return
    if not services:
        await message.answer("لا توجد خدمات منشورة ومتاحة لهذا الحساب حاليًا.")
        return

    visible = []
    for item in services:
        if not isinstance(item, dict):
            continue
        if item.get("is_available") is False or item.get("api_orderable") is False:
            continue
        name = item.get("name") or item.get("title") or f"خدمة #{item.get('id', '?')}"
        service_id = item.get("id", "—")
        visible.append(f"• {name}  |  ID: {service_id}")
    if not visible:
        await message.answer("تمت مزامنة الكتالوج، لكن لا توجد خدمات قابلة للطلب الآلي.")
        return

    # Telegram message limit is 4096 characters; split safely.
    header = f"🛍️ خدمات S7SH المتاحة ({len(visible)})\n\n"
    chunk = header
    sent = 0
    for line in visible:
        if len(chunk) + len(line) + 1 > 3800:
            await message.answer(chunk)
            sent += 1
            chunk = ""
        chunk += line + "\n"
    if chunk:
        await message.answer(chunk)
        sent += 1
    await message.answer("ℹ️ الأسعار والباقات التفصيلية وعروض السعر ستُعرض في خطوة الشراء التالية. الشراء الحقيقي غير مفعّل حاليًا.")


@router.message(F.text == "👤 حسابي")
async def account_handler(message: Message) -> None:
    client = _client()
    if client is None:
        await message.answer("لم يتم ربط حساب S7SH بعد. حسابك المحلي سيظهر بعد تفعيل قاعدة البيانات.")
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
