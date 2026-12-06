import asyncio
import logging

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from bot.config import get_settings
from bot.db.repositories import register_telegram_user
from bot.keyboards.main_menu import main_menu

router = Router()
logger = logging.getLogger(__name__)


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    settings = get_settings()
    user = message.from_user
    if user is not None and settings.database_url:
        try:
            await register_telegram_user(
                telegram_id=user.id,
                username=user.username,
                first_name=user.first_name,
                language_code=user.language_code,
                admin_ids=settings.admin_id_set,
            )
        except Exception:
            logger.exception("Failed to persist Telegram user during /start")

    await message.answer(
        "مرحبًا بك في CR7-DZ 🇩🇿\n"
        "بوت الشحن والاشتراكات. اختر أحد الخيارات من القائمة.",
        reply_markup=main_menu(),
    )
