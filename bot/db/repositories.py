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


async def list_recent_users(limit: int = 10) -> list[dict[str, Any]]:
    """Return a small, privacy-conscious user list for authorized admin commands."""
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        statement = (
            select(User.telegram_id, User.username, User.first_name, User.is_active, User.is_admin)
            .order_by(User.created_at.desc())
            .limit(max(1, min(limit, 20)))
        )
        rows = (await session.execute(statement)).all()
        return [
            {
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
                "is_active": row.is_active,
                "is_admin": row.is_admin,
            }
            for row in rows
        ]


async def set_user_active_status(
    *, target_telegram_id: int, actor_telegram_id: int, is_active: bool
) -> str:
    """Enable/disable a non-admin account and record the action atomically."""
    from sqlalchemy import select

    from bot.db.models import AuditLog

    factory = get_session_factory()
    async with factory() as session, session.begin():
        target = (
            await session.execute(
                select(User).where(User.telegram_id == target_telegram_id).with_for_update()
            )
        ).scalar_one_or_none()
        if target is None:
            return "not_found"
        if target.is_admin:
            return "admin_protected"
        if target.telegram_id == actor_telegram_id:
            return "self_protected"
        if target.is_active is is_active:
            return "unchanged"

        target.is_active = is_active
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="user_unblocked" if is_active else "user_blocked",
                target_type="telegram_user",
                target_id=str(target_telegram_id),
                details={"is_active": is_active},
            )
        )
        return "updated"


async def list_catalog_services(limit: int = 20) -> list[dict[str, Any]]:
    """Read a bounded catalog snapshot for the administrator."""
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        statement = (
            select(
                CatalogService.id,
                CatalogService.name,
                CatalogService.is_available,
                CatalogService.api_orderable,
                CatalogService.synced_at,
            )
            .order_by(CatalogService.name.asc())
            .limit(max(1, min(limit, 50)))
        )
        rows = (await session.execute(statement)).all()
        return [
            {
                "id": row.id,
                "name": row.name,
                "is_available": row.is_available,
                "api_orderable": row.api_orderable,
                "synced_at": row.synced_at,
            }
            for row in rows
        ]


async def get_user_active_status(telegram_id: int) -> bool | None:
    """Return account activity, or None when the Telegram account is not registered."""
    from sqlalchemy import select

    factory = get_session_factory()
    async with factory() as session:
        return await session.scalar(
            select(User.is_active).where(User.telegram_id == telegram_id)
        )


async def list_orders_for_telegram_user(telegram_id: int, limit: int = 10) -> list[dict[str, Any]]:
    """Return only the requesting Telegram user's orders, newest first."""
    from sqlalchemy import select

    from bot.db.models import Order

    factory = get_session_factory()
    async with factory() as session:
        statement = (
            select(
                Order.id,
                Order.order_uuid,
                Order.service_id,
                Order.merchant_item_ref,
                Order.payment_status,
                Order.fulfillment_status,
                Order.notification_status,
                Order.provider_status,
                Order.total_minor,
                Order.currency,
                Order.created_at,
                Order.estimated_completion_at,
                Order.rejection_reason,
            )
            .join(User, User.id == Order.user_id)
            .where(User.telegram_id == telegram_id)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(max(1, min(limit, 20)))
        )
        rows = (await session.execute(statement)).all()
        return [
            {
                "id": row.id,
                "order_uuid": row.order_uuid,
                "service_id": row.service_id,
                "item_ref": row.merchant_item_ref,
                "payment_status": row.payment_status,
                "fulfillment_status": row.fulfillment_status,
                "notification_status": row.notification_status,
                "provider_status": row.provider_status,
                "total_minor": row.total_minor,
                "currency": row.currency,
                "created_at": row.created_at,
                "estimated_completion_at": row.estimated_completion_at,
                "rejection_reason": row.rejection_reason,
            }
            for row in rows
        ]


async def list_recent_orders_admin(limit: int = 20) -> list[dict[str, Any]]:
    """Return a bounded order overview for server-authorized administrators."""
    from sqlalchemy import select

    from bot.db.models import Order

    factory = get_session_factory()
    async with factory() as session:
        statement = (
            select(
                Order.id,
                Order.order_uuid,
                Order.service_id,
                Order.merchant_item_ref,
                Order.payment_status,
                Order.fulfillment_status,
                Order.notification_status,
                Order.provider_status,
                Order.total_minor,
                Order.currency,
                Order.created_at,
                User.telegram_id,
                User.username,
                User.first_name,
            )
            .join(User, User.id == Order.user_id)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .limit(max(1, min(limit, 50)))
        )
        rows = (await session.execute(statement)).all()
        return [
            {
                "id": row.id,
                "order_uuid": row.order_uuid,
                "service_id": row.service_id,
                "item_ref": row.merchant_item_ref,
                "payment_status": row.payment_status,
                "fulfillment_status": row.fulfillment_status,
                "notification_status": row.notification_status,
                "provider_status": row.provider_status,
                "total_minor": row.total_minor,
                "currency": row.currency,
                "created_at": row.created_at,
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
            }
            for row in rows
        ]
