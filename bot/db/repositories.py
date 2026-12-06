"""Small persistence operations; no balance mutation or payment processing here."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from bot.db.engine import get_session_factory
from bot.db.models import User, Wallet


async def register_telegram_user(*, telegram_id: int, username: str | None, first_name: str | None, language_code: str | None, admin_ids: set[int]) -> None:
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            statement = insert(User).values(
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                language_code=language_code,
                is_admin=telegram_id in admin_ids,
            ).on_conflict_do_update(
                index_elements=[User.telegram_id],
                set_={"username": username, "first_name": first_name, "language_code": language_code},
            ).returning(User.id)
            user_id = (await session.execute(statement)).scalar_one()
            wallet_exists = await session.scalar(select(Wallet.id).where(Wallet.user_id == user_id))
            if wallet_exists is None:
                session.add(Wallet(user_id=user_id, currency="DZD", balance_minor=0, held_minor=0))
