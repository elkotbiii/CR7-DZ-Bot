from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from bot.config import get_settings
from bot.db.repositories import (
    get_wallet_snapshot,
    list_orders_for_telegram_user,
    sync_catalog_services,
    create_deposit_request,
    attach_deposit_receipt,
    list_user_deposit_requests,
    get_deposit_exchange_rate,
)
from bot.keyboards.catalog import service_keyboard
from bot.services.s7sh_client import S7SHClient, S7SHError
from bot.handlers.order_views import customer_order_card
from bot.services.deposit_rules import (
    PAYMENT_METHODS,
    format_usd_minor,
    method_minimum_dzd,
    normalize_payment_method,
    parse_positive_dzd_amount,
)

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
        f"الحالة: {'متاحة' if service.get('is_available') is True else 'غير متاحة'}",
        f"الطلب الآلي: {'مسموح' if service.get('api_orderable') is True else 'غير مسموح'}",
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
    if not get_settings().database_url:
        await message.answer("يلزم إعداد PostgreSQL قبل إنشاء طلبات الشحن.")
        return
    try:
        rate = await get_deposit_exchange_rate()
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Failed to read deposit exchange rate")
        await message.answer("تعذر قراءة سعر الصرف الآن.")
        return
    await message.answer(
        "💳 شحن محفظة CR7-DZ بالدولار\n"
        "الوسائل المقبولة فقط: OxaPay، Binance، Bybit، CCP، BaridiMob.\n"
        "الحد الأدنى لـ CCP وBaridiMob هو 500 دج.\n"
        f"سعر التحويل الحالي: 1 USD = {rate} DZD.\n"
        "كل طلب يخضع لمراجعة الإدارة، ولا يضاف الرصيد قبل الموافقة.\n"
        "⚠️ بيانات الاستلام الرسمية لم تُضبط بعد؛ لا ترسل أموالًا حتى تظهر لك بيانات التحويل المعتمدة.\n\n"
        "لإنشاء طلب: /deposit المبلغ طريقة الدفع [رقم العملية]\n"
        "مثال: /deposit 1000 CCP\n"
        "بعد الدفع وفق بيانات الاستلام المعتمدة، أرسل صورة الإيصال مع كتابة رقم الطلب في التعليق مثل: #15.\n"
        "لعرض طلباتك: /my_deposits"
    )


@router.message(Command("deposit"))
async def create_deposit_handler(message: Message, command: CommandObject) -> None:
    if message.from_user is None or not get_settings().database_url:
        await message.answer("يلزم تسجيل حسابك وإعداد PostgreSQL أولًا.")
        return
    parts = (command.args or "").strip().split(maxsplit=2)
    if len(parts) < 2:
        await message.answer("استخدم: /deposit المبلغ طريقة_الدفع [رقم_العملية]\nمثال: /deposit 1000 CCP")
        return
    amount = parse_positive_dzd_amount(parts[0])
    method = normalize_payment_method(parts[1])
    if amount is None or method is None:
        await message.answer("المبلغ يجب أن يكون عددًا صحيحًا موجبًا، وطريقة الدفع من الوسائل المعتمدة فقط.")
        return
    minimum = method_minimum_dzd(method)
    if amount < minimum:
        await message.answer(f"الحد الأدنى لطريقة {PAYMENT_METHODS[method]} هو {minimum} دج.")
        return
    reference = parts[2].strip() if len(parts) > 2 else None
    if reference and len(reference) > 180:
        await message.answer("رقم العملية طويل جدًا.")
        return
    try:
        result = await create_deposit_request(
            telegram_id=message.from_user.id,
            amount_dzd=amount,
            payment_method=method,
            transaction_reference=reference,
            admin_telegram_ids=get_settings().admin_id_set,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit request creation failed")
        await message.answer("تعذر إنشاء طلب الشحن. لم يتم تغيير رصيدك.")
        return
    if isinstance(result, str):
        messages = {
            "user_not_found": "لم يتم العثور على حسابك. أرسل /start أولًا.",
            "wallet_not_found": "محفظتك غير موجودة. تواصل مع الإدارة.",
            "wallet_currency_mismatch": "محفظتك ليست بالدولار؛ أوقفنا الطلب لحماية رصيدك.",
        }
        await message.answer(messages.get(result, "تعذر إنشاء طلب الشحن."))
        return
    status_text = "بانتظار مراجعة الإدارة بسبب إدخال رقم العملية" if reference else "بانتظار إرفاق صورة الإيصال"
    await message.answer(
        f"✅ تم إنشاء طلب الشحن #{result['id']}\n"
        f"المبلغ: {amount:,} DZD\n"
        f"السعر المحفوظ: 1 USD = {result['exchange_rate']} DZD\n"
        f"القيمة التقديرية: {format_usd_minor(result['quoted_credit_minor'])}\n"
        f"الطريقة: {PAYMENT_METHODS[method]}\n"
        f"الحالة: {status_text}\n"
        "لم تتم إضافة أي رصيد. لا ترسل المال قبل التأكد من بيانات الاستلام الرسمية."
    )


@router.message(F.photo)
async def deposit_receipt_handler(message: Message) -> None:
    if message.from_user is None or not get_settings().database_url:
        return
    photo = message.photo[-1]
    caption_parts = (message.caption or "").strip().split(maxsplit=1)
    if not caption_parts:
        await message.answer("اكتب رقم طلب الشحن في تعليق الصورة، مثال: #15")
        return
    deposit_token = caption_parts[0].removeprefix("#")
    if not deposit_token.isdecimal() or int(deposit_token) <= 0:
        await message.answer("تعليق الصورة يجب أن يبدأ برقم الطلب، مثال: #15")
        return
    transaction_reference = caption_parts[1].strip() if len(caption_parts) > 1 else None
    try:
        result = await attach_deposit_receipt(
            telegram_id=message.from_user.id,
            deposit_id=int(deposit_token),
            file_id=photo.file_id,
            file_unique_id=photo.file_unique_id,
            transaction_reference=transaction_reference,
            admin_telegram_ids=get_settings().admin_id_set,
        )
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Deposit receipt attachment failed")
        await message.answer("تعذر حفظ الإيصال. حاول مجددًا.")
        return
    if result == "submitted":
        await message.answer("📨 تم إرفاق الإيصال وإرسال طلبك إلى مراجعة الإدارة. لم يُضف أي رصيد بعد.")
    elif result == "no_receipt_request":
        await message.answer("لم يتم العثور على طلبك بهذا الرقم ينتظر إيصالًا. تحقق من الرقم والحساب.")
    else:
        await message.answer("لم يتم العثور على حسابك النشط.")


@router.message(Command("my_deposits"))
async def my_deposits_handler(message: Message) -> None:
    if message.from_user is None or not get_settings().database_url:
        await message.answer("سجل طلبات الشحن غير متاح حاليًا.")
        return
    try:
        items = await list_user_deposit_requests(message.from_user.id, 10)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Customer deposit history failed")
        await message.answer("تعذر قراءة طلبات الشحن.")
        return
    if not items:
        await message.answer("لا توجد طلبات شحن لحسابك.")
        return
    labels = {
        "awaiting_receipt": "بانتظار الإيصال",
        "awaiting_admin": "بانتظار مراجعة الإدارة",
        "approved": "مقبول ومضاف للمحفظة",
        "rejected": "مرفوض",
    }
    lines = ["💳 آخر طلبات الشحن:"]
    for item in items:
        lines.append(
            f"#{item['id']} · {item['amount_dzd']:,} DZD · "
            f"{PAYMENT_METHODS.get(item['payment_method'], item['payment_method'])} · "
            f"{format_usd_minor(item['approved_credit_minor'] or item['quoted_credit_minor'])} · "
            f"{labels.get(item['status'], item['status'])}"
        )
        if item["rejection_reason"]:
            lines.append(f"سبب الرفض: {item['rejection_reason'][:300]}")
    await message.answer("\n".join(lines))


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
        "📦 آخر طلباتك (كل حالة معروضة بشكل مستقل):\n\n" + "\n\n".join(cards),
        parse_mode="HTML",
    )


@router.message(F.text == "📞 الدعم")
async def support_handler(message: Message) -> None:
    await message.answer("📞 دعم CR7-DZ: تواصل مع الإدارة عبر قناة الدعم التي ستُضبط في إعدادات البوت.")
