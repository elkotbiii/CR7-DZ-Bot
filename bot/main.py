import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.config import get_settings
from bot.handlers import admin, menu, start
from bot.middlewares.access import ActiveUserMiddleware


async def main() -> None:
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    bot = Bot(token=settings.bot_token.get_secret_value())
    dispatcher = Dispatcher()
    access_middleware = ActiveUserMiddleware()
    dispatcher.message.middleware(access_middleware)
    dispatcher.callback_query.middleware(access_middleware)
    dispatcher.include_routers(start.router, menu.router, admin.router)

    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
