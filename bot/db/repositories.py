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

async def update_order_fulfillment_status(
    *,
    order_id: int,
    actor_telegram_id: int,
    target_status: str,
    rejection_reason: str | None = None,
) -> str:
    """Apply one locked, audited fulfillment transition; never touches payment or money."""
    from datetime import datetime, timezone

    from sqlalchemy import select

    from bot.db.models import AuditLog, NotificationOutbox, Order, User
    from bot.services.order_lifecycle import can_transition_fulfillment
    from bot.services.notifications import build_fulfillment_notification

    reason = rejection_reason.strip() if rejection_reason else None
    if target_status == "rejected" and not reason:
        return "reason_required"
    if reason and len(reason) > 1000:
        return "reason_too_long"

    factory = get_session_factory()
    async with factory() as session, session.begin():
        order = (
            await session.execute(
                select(Order).where(Order.id == order_id).with_for_update()
            )
        ).scalar_one_or_none()
        if order is None:
            return "not_found"
        previous = order.fulfillment_status
        if not can_transition_fulfillment(previous, target_status):
            return "invalid_transition"

        recipient_id = await session.scalar(
            select(User.telegram_id).where(User.id == order.user_id)
        )
        if recipient_id is None:
            return "recipient_not_found"

        order.fulfillment_status = target_status
        order.notification_status = "pending"
        if target_status == "rejected":
            order.rejection_reason = reason
        elif target_status == "completed":
            order.completed_at = datetime.now(timezone.utc)

        session.add(
            NotificationOutbox(
                order_id=order.id,
                event_key=f"order:{order.id}:fulfillment:{target_status}",
                recipient_telegram_id=recipient_id,
                message_text=build_fulfillment_notification(
                    order_id=order.id,
                    fulfillment_status=target_status,
                    rejection_reason=reason,
                ),
                status="pending",
            )
        )
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action=f"order_fulfillment_{target_status}",
                target_type="order",
                target_id=str(order.id),
                details={
                    "from": previous,
                    "to": target_status,
                    "rejection_reason": reason if target_status == "rejected" else None,
                },
            )
        )
        return "updated"


async def set_order_estimated_completion(
    *,
    order_id: int,
    actor_telegram_id: int,
    estimated_completion_at: Any,
) -> str:
    """Set a future ETA on a non-terminal order and audit the change."""
    from datetime import datetime, timezone

    from sqlalchemy import select

    from bot.db.models import AuditLog, Order

    if not isinstance(estimated_completion_at, datetime):
        return "invalid_datetime"
    if estimated_completion_at.tzinfo is None or estimated_completion_at.utcoffset() is None:
        return "timezone_required"
    if estimated_completion_at <= datetime.now(timezone.utc):
        return "must_be_future"

    factory = get_session_factory()
    async with factory() as session, session.begin():
        order = (
            await session.execute(
                select(Order).where(Order.id == order_id).with_for_update()
            )
        ).scalar_one_or_none()
        if order is None:
            return "not_found"
        if order.fulfillment_status in {"completed", "rejected"}:
            return "terminal_order"
        order.estimated_completion_at = estimated_completion_at
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="order_eta_updated",
                target_type="order",
                target_id=str(order.id),
                details={"estimated_completion_at": estimated_completion_at.isoformat()},
            )
        )
        return "updated"

async def list_notification_outbox(limit: int = 20) -> list[dict[str, Any]]:
    """List recent notification attempts for an administrator."""
    from sqlalchemy import select

    from bot.db.models import NotificationOutbox

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(
                select(NotificationOutbox)
                .order_by(NotificationOutbox.created_at.desc(), NotificationOutbox.id.desc())
                .limit(max(1, min(limit, 50)))
            )
        ).scalars().all()
        return [
            {
                "id": row.id,
                "order_id": row.order_id,
                "recipient_telegram_id": row.recipient_telegram_id,
                "message_text": row.message_text,
                "status": row.status,
                "attempts": row.attempts,
                "last_error": row.last_error,
                "created_at": row.created_at,
                "sent_at": row.sent_at,
                "telegram_message_id": row.telegram_message_id,
            }
            for row in rows
        ]


async def claim_notification_for_send(
    *, notification_id: int, actor_telegram_id: int
) -> dict[str, Any] | str:
    """Atomically claim one pending event; sending rows are never auto-reclaimed."""
    from sqlalchemy import select

    from bot.db.models import AuditLog, NotificationOutbox

    factory = get_session_factory()
    async with factory() as session, session.begin():
        item = (
            await session.execute(
                select(NotificationOutbox)
                .where(NotificationOutbox.id == notification_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item is None:
            return "not_found"
        if item.status != "pending":
            return f"not_pending:{item.status}"

        item.status = "sending"
        item.attempts += 1
        item.last_error = None
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="notification_send_claimed",
                target_type="notification",
                target_id=str(item.id),
                details={"order_id": item.order_id, "attempt": item.attempts},
            )
        )
        return {
            "id": item.id,
            "order_id": item.order_id,
            "recipient_telegram_id": item.recipient_telegram_id,
            "message_text": item.message_text,
        }


async def finish_notification_attempt(
    *,
    notification_id: int,
    actor_telegram_id: int,
    outcome: str,
    error: str | None = None,
    telegram_message_id: int | None = None,
) -> str:
    """Record sent/definite failure/ambiguous outcome after one Telegram attempt."""
    from datetime import datetime, timezone

    from sqlalchemy import select

    from bot.db.models import AuditLog, NotificationOutbox, Order

    if outcome not in {"sent", "failed", "unknown"}:
        return "invalid_outcome"

    factory = get_session_factory()
    async with factory() as session, session.begin():
        item = (
            await session.execute(
                select(NotificationOutbox)
                .where(NotificationOutbox.id == notification_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item is None:
            return "not_found"
        if item.status != "sending":
            return "not_sending"

        item.status = outcome
        item.last_error = error[:1000] if error else None
        if outcome == "sent":
            item.sent_at = datetime.now(timezone.utc)
            item.telegram_message_id = telegram_message_id

        order = (
            await session.execute(
                select(Order).where(Order.id == item.order_id).with_for_update()
            )
        ).scalar_one_or_none()
        if order is not None:
            await _refresh_order_notification_status(session, order)

        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action=f"notification_{outcome}",
                target_type="notification",
                target_id=str(item.id),
                details={
                    "order_id": item.order_id,
                    "attempt": item.attempts,
                    "telegram_message_id": telegram_message_id,
                    "error": error[:300] if error else None,
                },
            )
        )
        return "updated"


async def retry_definitely_failed_notification(
    *, notification_id: int, actor_telegram_id: int
) -> str:
    """Requeue only explicit Telegram rejections, never ambiguous network outcomes."""
    from sqlalchemy import select

    from bot.db.models import AuditLog, NotificationOutbox, Order

    factory = get_session_factory()
    async with factory() as session, session.begin():
        item = (
            await session.execute(
                select(NotificationOutbox)
                .where(NotificationOutbox.id == notification_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item is None:
            return "not_found"
        if item.status != "failed":
            return f"not_retryable:{item.status}"

        item.status = "pending"
        item.last_error = None
        order = (
            await session.execute(
                select(Order).where(Order.id == item.order_id).with_for_update()
            )
        ).scalar_one_or_none()
        if order is not None:
            await _refresh_order_notification_status(session, order)

        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="notification_requeued",
                target_type="notification",
                target_id=str(item.id),
                details={"order_id": item.order_id, "attempts": item.attempts},
            )
        )
        return "updated"


async def confirm_notification_delivered(
    *, notification_id: int, actor_telegram_id: int
) -> str:
    """Resolve a sending/unknown event as sent after an administrator verifies delivery."""
    from datetime import datetime, timezone

    from sqlalchemy import select

    from bot.db.models import AuditLog, NotificationOutbox, Order

    factory = get_session_factory()
    async with factory() as session, session.begin():
        item = (
            await session.execute(
                select(NotificationOutbox)
                .where(NotificationOutbox.id == notification_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item is None:
            return "not_found"
        if item.status not in {"sending", "unknown"}:
            return f"not_confirmable:{item.status}"

        item.status = "sent"
        item.sent_at = datetime.now(timezone.utc)
        order = (
            await session.execute(
                select(Order).where(Order.id == item.order_id).with_for_update()
            )
        ).scalar_one_or_none()
        if order is not None:
            await _refresh_order_notification_status(session, order)
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="notification_delivery_confirmed",
                target_type="notification",
                target_id=str(item.id),
                details={"order_id": item.order_id, "attempts": item.attempts},
            )
        )
        return "updated"

async def _refresh_order_notification_status(session: Any, order: Any) -> None:
    """Derive the order summary from all durable events, not just one older attempt."""
    from sqlalchemy import select

    from bot.db.models import NotificationOutbox

    pending = await session.scalar(
        select(func.count()).select_from(NotificationOutbox).where(
            NotificationOutbox.order_id == order.id,
            NotificationOutbox.status.in_(("pending", "sending")),
        )
    )
    unresolved = await session.scalar(
        select(func.count()).select_from(NotificationOutbox).where(
            NotificationOutbox.order_id == order.id,
            NotificationOutbox.status.in_(("failed", "unknown")),
        )
    )
    if pending:
        order.notification_status = "pending"
    elif unresolved:
        order.notification_status = "failed"
    else:
        order.notification_status = "sent"

