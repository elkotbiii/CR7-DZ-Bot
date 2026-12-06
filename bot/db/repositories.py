"""Persistence operations; no balance mutation or payment processing here."""
from typing import Any

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from bot.db.engine import get_session_factory
from bot.db.models import CatalogService, User, Wallet


async def register_telegram_user(*, telegram_id: int, username: str | None, first_name: str | None, language_code: str | None, admin_ids: set[int]) -> None:
    factory = get_session_factory()
    async with factory() as session, session.begin():
        statement = (
            insert(User)
            .values(telegram_id=telegram_id, username=username, first_name=first_name,
                   language_code=language_code, is_admin=telegram_id in admin_ids)
            .on_conflict_do_update(
                index_elements=[User.telegram_id],
                set_={"username": username, "first_name": first_name,
                      "language_code": language_code, "is_admin": telegram_id in admin_ids},
            )
            .returning(User.id)
        )
        user_id = (await session.execute(statement)).scalar_one()
        wallet_statement = (
            insert(Wallet)
            .values(user_id=user_id, currency="DZD", balance_minor=0, held_minor=0)
            .on_conflict_do_nothing(index_elements=[Wallet.user_id])
        )
        await session.execute(wallet_statement)


async def sync_catalog_services(services: list[dict[str, Any]]) -> int:
    """Upsert public catalog snapshots only; never creates orders or changes money."""
    factory = get_session_factory()
    saved = 0
    async with factory() as session, session.begin():
        for item in services:
            if not isinstance(item, dict):
                continue
            service_id = item.get("id")
            if service_id is None:
                continue
            values = {
                "id": str(service_id)[:96],
                "name": str(item.get("name") or item.get("title") or f"Service {service_id}")[:255],
                "description": str(item.get("description") or "")[:10000] or None,
                "is_available": item.get("is_available") is True,
                "api_orderable": item.get("api_orderable") is True,
                "payload": item,
                "synced_at": func.now(),
            }
            statement = insert(CatalogService).values(**values).on_conflict_do_update(
                index_elements=[CatalogService.id],
                set_={"name": values["name"], "description": values["description"],
                      "is_available": values["is_available"], "api_orderable": values["api_orderable"],
                      "payload": values["payload"], "synced_at": func.now()},
            )
            await session.execute(statement)
            saved += 1
    return saved


async def get_wallet_snapshot(telegram_id: int) -> dict[str, Any] | None:
    """Return a read-only local wallet snapshot for one Telegram account."""
    from sqlalchemy import select

    from bot.db.models import Wallet

    factory = get_session_factory()
    async with factory() as session:
        statement = (
            select(Wallet.currency, Wallet.balance_minor, Wallet.held_minor)
            .join(User, User.id == Wallet.user_id)
            .where(User.telegram_id == telegram_id, User.is_active.is_(True))
        )
        row = (await session.execute(statement)).one_or_none()
        if row is None:
            return None
        return {
            "currency": row.currency,
            "balance_minor": row.balance_minor,
            "held_minor": row.held_minor,
        }


async def get_admin_dashboard_stats() -> dict[str, int]:
    """Read aggregate counts only; this function never mutates account data."""
    from sqlalchemy import func, select

    from bot.db.models import Order

    factory = get_session_factory()
    async with factory() as session:
        users = await session.scalar(select(func.count()).select_from(User))
        services = await session.scalar(select(func.count()).select_from(CatalogService))
        orders = await session.scalar(select(func.count()).select_from(Order))
        return {
            "users": int(users or 0),
            "services": int(services or 0),
            "orders": int(orders or 0),
        }
