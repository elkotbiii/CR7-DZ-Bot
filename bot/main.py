import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.config import get_settings
from bot.handlers import admin, menu, start
from bot.middlewares.access import ActiveUserMiddleware
from bot.services.process_lock import PostgresProcessLock


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if not settings.database_url.strip():
        raise RuntimeError("DATABASE_URL is required to run CR7-DZ")
    if not settings.admin_id_set:
        raise RuntimeError("ADMIN_IDS must contain at least one numeric Telegram ID")

    process_lock = PostgresProcessLock(settings.database_url)
    await process_lock.acquire()

    bot: Bot | None = None
    try:
        bot = Bot(token=settings.bot_token.get_secret_value())
        dispatcher = Dispatcher()
        access_middleware = ActiveUserMiddleware()
        dispatcher.message.middleware(access_middleware)
        dispatcher.callback_query.middleware(access_middleware)
        dispatcher.include_routers(start.router, menu.router, admin.router)

        await dispatcher.start_polling(bot)
    finally:
        try:
            if bot is not None:
                await bot.session.close()
        finally:
            await process_lock.release()


if __name__ == "__main__":
    asyncio.run(main())
