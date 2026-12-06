from aiogram import F, Router
from aiogram.types import Message

router = Router()


@router.message(F.text == "🛍️ الخدمات")
async def services_handler(message: Message) -> None:
    await message.answer("قائمة الخدمات ستُحمّل من S7SH بعد إعداد الاتصال والتحقق منه.")


@router.message(F.text == "👤 حسابي")
async def account_handler(message: Message) -> None:
    await message.answer("سيظهر رصيدك وبيانات حسابك بعد إعداد قاعدة البيانات والمحفظة.")


@router.message(F.text == "💳 شحن الرصيد")
async def deposit_handler(message: Message) -> None:
    await message.answer(
        "طرق الشحن المحلية قيد الإعداد. لن يتم اعتماد أي إيداع قبل التحقق من وصل الدفع."
    )


@router.message(F.text == "📦 طلباتي")
async def orders_handler(message: Message) -> None:
    await message.answer("ستظهر طلباتك هنا بعد تفعيل قاعدة البيانات.")


@router.message(F.text == "📞 الدعم")
async def support_handler(message: Message) -> None:
    await message.answer("للتواصل مع الدعم، يرجى مراسلة إدارة CR7-DZ.")
