from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.config import get_settings

router = Router()


@router.message(Command("admin"))
async def admin_handler(message: Message) -> None:
    settings = get_settings()
    if message.from_user is None or message.from_user.id not in settings.admin_id_set:
        await message.answer("⛔ هذا الأمر مخصص للإدارة فقط.")
        return

    await message.answer(
        "لوحة الإدارة الأولية CR7-DZ\n"
        "سيتم إضافة إدارة الخدمات والطلبات والإيداعات والمحافظ في المراحل التالية."
    )
