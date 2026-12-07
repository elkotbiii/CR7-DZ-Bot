"""Enforce persisted account suspension and registration for all bot updates."""
import logging

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from bot.config import get_settings
from bot.db.repositories import get_user_active_status

logger = logging.getLogger(__name__)


class ActiveUserMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        settings = get_settings()
        user = data.get("event_from_user")
        if not settings.database_url or user is None:
            if isinstance(event, Message):
                await event.answer("تعذر التحقق من حسابك. حاول لاحقًا.")
            elif isinstance(event, CallbackQuery):
                await event.answer("تعذر التحقق من حسابك.", show_alert=True)
            return None

        try:
            active = await get_user_active_status(user.id)
        except Exception:
            logger.exception("Could not verify Telegram account activity")
            if isinstance(event, Message):
                await event.answer("تعذر التحقق من حالة حسابك مؤقتًا. حاول لاحقًا.")
            elif isinstance(event, CallbackQuery):
                await event.answer("تعذر التحقق من حالة حسابك مؤقتًا.", show_alert=True)
            return None

        if active is None:
            # New users must be allowed to reach /start so their account can be created.
            if isinstance(event, Message) and event.text:
                command = event.text.split(maxsplit=1)[0].split("@", 1)[0]
                if command == "/start":
                    return await handler(event, data)
            if isinstance(event, Message):
                await event.answer("حسابك غير مسجل بعد. أرسل /start لبدء التسجيل.")
            elif isinstance(event, CallbackQuery):
                await event.answer("حسابك غير مسجل بعد. أرسل /start.", show_alert=True)
            return None

        if active is False:
            if isinstance(event, Message):
                await event.answer("⛔ حسابك موقوف مؤقتًا. تواصل مع الإدارة للمراجعة.")
            elif isinstance(event, CallbackQuery):
                await event.answer("حسابك موقوف مؤقتًا.", show_alert=True)
            return None

        return await handler(event, data)
