from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from bot.keyboards.main_menu import main_menu

router = Router()


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    await message.answer(
        "مرحبًا بك في CR7-DZ 🇩🇿\n"
        "بوت الشحن والاشتراكات. اختر أحد الخيارات من القائمة.",
        reply_markup=main_menu(),
    )
