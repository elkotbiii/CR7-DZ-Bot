"""Persistence operations for catalog, orders, deposits, and audited wallet credits."""
from typing import Any
from decimal import Decimal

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
            .values(user_id=user_id, currency="USD", balance_minor=0, held_minor=0)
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
                "deposit_id": row.deposit_id,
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
                details={"order_id": item.order_id, "deposit_id": item.deposit_id, "attempt": item.attempts},
            )
        )
        return {
            "id": item.id,
            "order_id": item.order_id,
            "deposit_id": item.deposit_id,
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

async def get_deposit_exchange_rate() -> str:
    from sqlalchemy import select
    from bot.db.models import AppSetting

    factory = get_session_factory()
    async with factory() as session:
        value = await session.scalar(
            select(AppSetting.value).where(AppSetting.key == "dzd_per_usd")
        )
        return str(value or "250")


async def set_deposit_exchange_rate(
    *, rate: str, actor_telegram_id: int
) -> str:
    from bot.db.models import AppSetting, AuditLog
    from bot.services.deposit_rules import parse_exchange_rate

    normalized = parse_exchange_rate(rate)
    factory = get_session_factory()
    async with factory() as session, session.begin():
        current = await session.get(AppSetting, "dzd_per_usd")
        previous = current.value if current else None
        if current is None:
            session.add(AppSetting(key="dzd_per_usd", value=str(normalized)))
        else:
            current.value = str(normalized)
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="deposit_exchange_rate_updated",
                target_type="app_setting",
                target_id="dzd_per_usd",
                details={"from": previous, "to": str(normalized)},
            )
        )
    return str(normalized)


async def get_wallet_ledger_reconciliation() -> dict[str, Any]:
    """Read-only comparison of wallet balances against their complete ledger totals."""
    from sqlalchemy import func, select
    from bot.db.models import WalletLedger

    ledger_summary = (
        select(
            WalletLedger.wallet_id.label("wallet_id"),
            func.coalesce(func.sum(WalletLedger.amount_minor), 0).label("ledger_total"),
            func.count(WalletLedger.id).filter(
                WalletLedger.currency != "USD"
            ).label("currency_mismatch_count"),
        )
        .group_by(WalletLedger.wallet_id)
        .subquery()
    )

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(
                select(
                    Wallet.id,
                    User.telegram_id,
                    Wallet.currency,
                    Wallet.balance_minor,
                    Wallet.held_minor,
                    func.coalesce(ledger_summary.c.ledger_total, 0).label("ledger_total"),
                    func.coalesce(
                        ledger_summary.c.currency_mismatch_count, 0
                    ).label("currency_mismatch_count"),
                )
                .join(User, User.id == Wallet.user_id)
                .outerjoin(ledger_summary, ledger_summary.c.wallet_id == Wallet.id)
                .order_by(Wallet.id.asc())
            )
        ).all()

    mismatches = []
    for row in rows:
        reasons = []
        if row.currency != "USD":
            reasons.append("wallet_currency_not_usd")
        if row.balance_minor != row.ledger_total:
            reasons.append("balance_differs_from_ledger")
        if row.balance_minor < 0 or row.held_minor < 0:
            reasons.append("negative_wallet_amount")
        if row.currency_mismatch_count:
            reasons.append("ledger_currency_mismatch")
        if reasons:
            mismatches.append(
                {
                    "wallet_id": row.id,
                    "telegram_id": row.telegram_id,
                    "currency": row.currency,
                    "balance_minor": row.balance_minor,
                    "held_minor": row.held_minor,
                    "ledger_total_minor": row.ledger_total,
                    "currency_mismatch_count": row.currency_mismatch_count,
                    "reasons": reasons,
                }
            )

    return {
        "wallet_count": len(rows),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:50],
    }


async def create_deposit_request(
    *,
    telegram_id: int,
    amount_dzd: int,
    payment_method: str,
    transaction_reference: str | None = None,
    admin_telegram_ids: set[int] | None = None,
) -> dict[str, Any] | str:
    from sqlalchemy import select
    from bot.db.models import AppSetting, AuditLog, DepositRequest, NotificationOutbox, User, Wallet
    from bot.services.deposit_rules import method_minimum_dzd, quote_usd_minor

    factory = get_session_factory()
    async with factory() as session, session.begin():
        user = (
            await session.execute(
                select(User).where(User.telegram_id == telegram_id, User.is_active.is_(True))
            )
        ).scalar_one_or_none()
        if user is None:
            return "user_not_found"
        wallet = (
            await session.execute(
                select(Wallet).where(Wallet.user_id == user.id).with_for_update()
            )
        ).scalar_one_or_none()
        if wallet is None:
            return "wallet_not_found"
        if wallet.currency != "USD":
            return "wallet_currency_mismatch"

        if payment_method not in {"oxapay", "binance", "bybit", "ccp", "baridimob"}:
            return "invalid_method"
        if amount_dzd < method_minimum_dzd(payment_method):
            return "below_minimum"
        setting = await session.get(AppSetting, "dzd_per_usd")
        rate_text = setting.value if setting else "250"
        quoted = quote_usd_minor(amount_dzd, Decimal(rate_text))
        if quoted <= 0 or quoted > 9_223_372_036_854_775_807:
            return "quote_out_of_range"
        status = "awaiting_admin" if transaction_reference else "awaiting_receipt"
        item = DepositRequest(
            user_id=user.id,
            payment_method=payment_method,
            amount_dzd=amount_dzd,
            exchange_rate=rate_text,
            quoted_credit_minor=quoted,
            status=status,
            transaction_reference=transaction_reference[:180] if transaction_reference else None,
        )
        session.add(item)
        await session.flush()
        for admin_id in sorted({value for value in (admin_telegram_ids or set()) if value > 0}):
            session.add(
                NotificationOutbox(
                    order_id=None,
                    deposit_id=item.id,
                    event_key=f"deposit:{item.id}:created:admin:{admin_id}",
                    recipient_telegram_id=admin_id,
                    message_text=(
                        "💳 طلب شحن جديد في CR7-DZ\n"
                        f"رقم الطلب: #{item.id}\n"
                        f"العميل: {telegram_id}\n"
                        f"المبلغ: {amount_dzd:,} DZD عبر {payment_method}\n"
                        "راجع /deposits ثم افتح التفاصيل عبر /deposit_receipt ID."
                    ),
                    status="pending",
                )
            )
        session.add(
            AuditLog(
                actor_telegram_id=telegram_id,
                action="deposit_requested",
                target_type="deposit",
                target_id=str(item.id),
                details={
                    "amount_dzd": amount_dzd,
                    "payment_method": payment_method,
                    "exchange_rate": rate_text,
                    "quoted_credit_minor": quoted,
                    "has_transaction_reference": bool(transaction_reference),
                },
            )
        )
        return {
            "id": item.id,
            "amount_dzd": item.amount_dzd,
            "payment_method": item.payment_method,
            "exchange_rate": item.exchange_rate,
            "quoted_credit_minor": item.quoted_credit_minor,
            "status": item.status,
        }


async def attach_deposit_receipt(
    *,
    telegram_id: int,
    deposit_id: int,
    file_id: str,
    file_unique_id: str,
    transaction_reference: str | None = None,
    admin_telegram_ids: set[int] | None = None,
) -> str:
    from sqlalchemy import select
    from bot.db.models import AuditLog, DepositRequest, NotificationOutbox, User

    factory = get_session_factory()
    async with factory() as session, session.begin():
        user_id = await session.scalar(
            select(User.id).where(User.telegram_id == telegram_id, User.is_active.is_(True))
        )
        if user_id is None:
            return "user_not_found"
        item = (
            await session.execute(
                select(DepositRequest)
                .where(
                    DepositRequest.id == deposit_id,
                    DepositRequest.user_id == user_id,
                    DepositRequest.status == "awaiting_receipt",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if item is None:
            return "no_receipt_request"
        item.receipt_file_id = file_id
        item.receipt_file_unique_id = file_unique_id
        if transaction_reference:
            item.transaction_reference = transaction_reference[:180]
        item.status = "awaiting_admin"
        for admin_id in sorted({value for value in (admin_telegram_ids or set()) if value > 0}):
            session.add(
                NotificationOutbox(
                    order_id=None,
                    deposit_id=item.id,
                    event_key=f"deposit:{item.id}:receipt:admin:{admin_id}",
                    recipient_telegram_id=admin_id,
                    message_text=(
                        "📨 وصل إيصال جديد لطلب شحن CR7-DZ\n"
                        f"رقم الطلب: #{item.id}\n"
                        f"العميل: {telegram_id}\n"
                        "افتح الإيصال بأمر /deposit_receipt "
                        f"{item.id} ثم راجع /deposits."
                    ),
                    status="pending",
                )
            )
        session.add(
            AuditLog(
                actor_telegram_id=telegram_id,
                action="deposit_receipt_submitted",
                target_type="deposit",
                target_id=str(item.id),
                details={"has_transaction_reference": bool(transaction_reference)},
            )
        )
        return "submitted"


async def list_user_deposit_requests(telegram_id: int, limit: int = 10) -> list[dict[str, Any]]:
    from sqlalchemy import select
    from bot.db.models import DepositRequest, User

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(
                select(DepositRequest)
                .join(User, User.id == DepositRequest.user_id)
                .where(User.telegram_id == telegram_id)
                .order_by(DepositRequest.created_at.desc(), DepositRequest.id.desc())
                .limit(max(1, min(limit, 20)))
            )
        ).scalars().all()
        return [
            {
                "id": row.id,
                "amount_dzd": row.amount_dzd,
                "payment_method": row.payment_method,
                "exchange_rate": row.exchange_rate,
                "quoted_credit_minor": row.quoted_credit_minor,
                "approved_credit_minor": row.approved_credit_minor,
                "status": row.status,
                "transaction_reference": row.transaction_reference,
                "rejection_reason": row.rejection_reason,
                "created_at": row.created_at,
            }
            for row in rows
        ]


async def list_deposit_requests_admin(limit: int = 20) -> list[dict[str, Any]]:
    from sqlalchemy import func, select
    from bot.db.models import DepositRequest, NotificationOutbox, User

    # Aggregate delivery state independently from the deposit's review/payment state.
    notification_summary = (
        select(
            NotificationOutbox.deposit_id.label("deposit_id"),
            func.count(NotificationOutbox.id).label("notification_total"),
            func.count(NotificationOutbox.id).filter(
                NotificationOutbox.status == "pending"
            ).label("notification_pending"),
            func.count(NotificationOutbox.id).filter(
                NotificationOutbox.status == "sending"
            ).label("notification_sending"),
            func.count(NotificationOutbox.id).filter(
                NotificationOutbox.status == "sent"
            ).label("notification_sent"),
            func.count(NotificationOutbox.id).filter(
                NotificationOutbox.status == "failed"
            ).label("notification_failed"),
            func.count(NotificationOutbox.id).filter(
                NotificationOutbox.status == "unknown"
            ).label("notification_unknown"),
        )
        .where(NotificationOutbox.deposit_id.is_not(None))
        .group_by(NotificationOutbox.deposit_id)
        .subquery()
    )

    factory = get_session_factory()
    async with factory() as session:
        rows = (
            await session.execute(
                select(
                    DepositRequest.id,
                    User.telegram_id,
                    User.username,
                    User.first_name,
                    DepositRequest.payment_method,
                    DepositRequest.amount_dzd,
                    DepositRequest.exchange_rate,
                    DepositRequest.quoted_credit_minor,
                    DepositRequest.approved_credit_minor,
                    DepositRequest.status,
                    DepositRequest.transaction_reference,
                    DepositRequest.receipt_file_id,
                    DepositRequest.rejection_reason,
                    DepositRequest.created_at,
                    notification_summary.c.notification_total,
                    notification_summary.c.notification_pending,
                    notification_summary.c.notification_sending,
                    notification_summary.c.notification_sent,
                    notification_summary.c.notification_failed,
                    notification_summary.c.notification_unknown,
                )
                .join(User, User.id == DepositRequest.user_id)
                .outerjoin(
                    notification_summary,
                    notification_summary.c.deposit_id == DepositRequest.id,
                )
                .order_by(DepositRequest.created_at.desc(), DepositRequest.id.desc())
                .limit(max(1, min(limit, 50)))
            )
        ).all()
        return [
            {
                "id": row.id,
                "telegram_id": row.telegram_id,
                "username": row.username,
                "first_name": row.first_name,
                "payment_method": row.payment_method,
                "amount_dzd": row.amount_dzd,
                "exchange_rate": row.exchange_rate,
                "quoted_credit_minor": row.quoted_credit_minor,
                "approved_credit_minor": row.approved_credit_minor,
                "status": row.status,
                "transaction_reference": row.transaction_reference,
                "receipt_file_id": row.receipt_file_id,
                "rejection_reason": row.rejection_reason,
                "created_at": row.created_at,
                "notification_total": row.notification_total or 0,
                "notification_pending": row.notification_pending or 0,
                "notification_sending": row.notification_sending or 0,
                "notification_sent": row.notification_sent or 0,
                "notification_failed": row.notification_failed or 0,
                "notification_unknown": row.notification_unknown or 0,
            }
            for row in rows
        ]



async def get_deposit_admin_detail(deposit_id: int) -> dict[str, Any] | None:
    """Return one deposit with its independent notification and audit timelines."""
    from sqlalchemy import select
    from bot.db.models import AuditLog, DepositRequest, NotificationOutbox, User

    factory = get_session_factory()
    async with factory() as session:
        row = (
            await session.execute(
                select(DepositRequest, User)
                .join(User, User.id == DepositRequest.user_id)
                .where(DepositRequest.id == deposit_id)
            )
        ).one_or_none()
        if row is None:
            return None
        deposit, user = row
        notifications = (
            await session.execute(
                select(NotificationOutbox)
                .where(NotificationOutbox.deposit_id == deposit_id)
                .order_by(NotificationOutbox.created_at.asc(), NotificationOutbox.id.asc())
            )
        ).scalars().all()
        audit_entries = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.target_type == "deposit", AuditLog.target_id == str(deposit_id))
                .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
                .limit(50)
            )
        ).scalars().all()

        return {
            "id": deposit.id,
            "telegram_id": user.telegram_id,
            "username": user.username,
            "first_name": user.first_name,
            "payment_method": deposit.payment_method,
            "amount_dzd": deposit.amount_dzd,
            "exchange_rate": deposit.exchange_rate,
            "quoted_credit_minor": deposit.quoted_credit_minor,
            "approved_credit_minor": deposit.approved_credit_minor,
            "status": deposit.status,
            "transaction_reference": deposit.transaction_reference,
            "has_receipt": bool(deposit.receipt_file_id),
            "rejection_reason": deposit.rejection_reason,
            "reviewed_by_telegram_id": deposit.reviewed_by_telegram_id,
            "reviewed_at": deposit.reviewed_at,
            "created_at": deposit.created_at,
            "notifications": [
                {
                    "id": item.id,
                    "recipient_telegram_id": item.recipient_telegram_id,
                    "status": item.status,
                    "attempts": item.attempts,
                    "last_error": item.last_error,
                    "telegram_message_id": item.telegram_message_id,
                    "created_at": item.created_at,
                    "sent_at": item.sent_at,
                }
                for item in notifications
            ],
            "audit": [
                {
                    "actor_telegram_id": item.actor_telegram_id,
                    "action": item.action,
                    "details": item.details or {},
                    "created_at": item.created_at,
                }
                for item in audit_entries
            ],
        }


async def approve_deposit_request(
    *,
    deposit_id: int,
    actor_telegram_id: int,
    approved_credit_minor: int | None = None,
) -> str:
    from datetime import datetime, timezone
    from sqlalchemy import select
    from bot.db.models import AuditLog, DepositRequest, NotificationOutbox, User, Wallet, WalletLedger

    factory = get_session_factory()
    async with factory() as session, session.begin():
        deposit = (
            await session.execute(
                select(DepositRequest)
                .where(DepositRequest.id == deposit_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if deposit is None:
            return "not_found"
        if deposit.status != "awaiting_admin":
            return f"not_approvable:{deposit.status}"
        credit = deposit.quoted_credit_minor if approved_credit_minor is None else approved_credit_minor
        if credit <= 0 or credit > 9_223_372_036_854_775_807:
            return "invalid_credit"

        recipient_id = await session.scalar(
            select(User.telegram_id).where(User.id == deposit.user_id)
        )
        if recipient_id is None:
            return "recipient_not_found"

        wallet = (
            await session.execute(
                select(Wallet).where(Wallet.user_id == deposit.user_id).with_for_update()
            )
        ).scalar_one_or_none()
        if wallet is None:
            return "wallet_not_found"
        if wallet.currency != "USD":
            return "wallet_currency_mismatch"
        if wallet.balance_minor > 9_223_372_036_854_775_807 - credit:
            return "wallet_balance_overflow"

        reference = f"deposit:{deposit.id}"
        existing = await session.scalar(
            select(WalletLedger.id).where(WalletLedger.reference == reference)
        )
        if existing is not None:
            return "already_credited"

        wallet.balance_minor += credit
        session.add(
            WalletLedger(
                wallet_id=wallet.id,
                entry_type="deposit_credit",
                amount_minor=credit,
                currency="USD",
                reference=reference,
                note=f"Deposit #{deposit.id}; {deposit.amount_dzd} DZD at {deposit.exchange_rate} DZD/USD",
            )
        )
        deposit.approved_credit_minor = credit
        deposit.status = "approved"
        deposit.reviewed_by_telegram_id = actor_telegram_id
        deposit.reviewed_at = datetime.now(timezone.utc)
        from bot.services.notifications import build_deposit_notification

        session.add(
            NotificationOutbox(
                order_id=None,
                deposit_id=deposit.id,
                event_key="deposit:" + str(deposit.id) + ":approved",
                recipient_telegram_id=recipient_id,
                message_text=build_deposit_notification(
                    deposit_id=deposit.id,
                    outcome="approved",
                    credit_minor=credit,
                ),
                status="pending",
            )
        )
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="deposit_approved",
                target_type="deposit",
                target_id=str(deposit.id),
                details={
                    "user_id": deposit.user_id,
                    "amount_dzd": deposit.amount_dzd,
                    "exchange_rate": deposit.exchange_rate,
                    "quoted_credit_minor": deposit.quoted_credit_minor,
                    "approved_credit_minor": credit,
                    "wallet_id": wallet.id,
                },
            )
        )
        return "approved"


async def reject_deposit_request(
    *, deposit_id: int, actor_telegram_id: int, reason: str
) -> str:
    from datetime import datetime, timezone
    from sqlalchemy import select
    from bot.db.models import AuditLog, DepositRequest, NotificationOutbox, User

    clean_reason = reason.strip()
    if not clean_reason:
        return "reason_required"
    if len(clean_reason) > 1000:
        return "reason_too_long"

    factory = get_session_factory()
    async with factory() as session, session.begin():
        deposit = (
            await session.execute(
                select(DepositRequest)
                .where(DepositRequest.id == deposit_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if deposit is None:
            return "not_found"
        if deposit.status not in {"awaiting_receipt", "awaiting_admin"}:
            return f"not_rejectable:{deposit.status}"
        recipient_id = await session.scalar(
            select(User.telegram_id).where(User.id == deposit.user_id)
        )
        if recipient_id is None:
            return "recipient_not_found"

        deposit.status = "rejected"
        deposit.rejection_reason = clean_reason
        from bot.services.notifications import build_deposit_notification

        session.add(
            NotificationOutbox(
                order_id=None,
                deposit_id=deposit.id,
                event_key="deposit:" + str(deposit.id) + ":rejected",
                recipient_telegram_id=recipient_id,
                message_text=build_deposit_notification(
                    deposit_id=deposit.id,
                    outcome="rejected",
                    rejection_reason=clean_reason,
                ),
                status="pending",
            )
        )
        deposit.reviewed_by_telegram_id = actor_telegram_id
        deposit.reviewed_at = datetime.now(timezone.utc)
        session.add(
            AuditLog(
                actor_telegram_id=actor_telegram_id,
                action="deposit_rejected",
                target_type="deposit",
                target_id=str(deposit.id),
                details={"user_id": deposit.user_id, "reason": clean_reason},
            )
        )
        return "rejected"

async def get_deposit_request_admin(deposit_id: int) -> dict[str, Any] | None:
    from sqlalchemy import select
    from bot.db.models import DepositRequest, User

    factory = get_session_factory()
    async with factory() as session:
        row = (
            await session.execute(
                select(
                    DepositRequest.id,
                    User.telegram_id,
                    DepositRequest.amount_dzd,
                    DepositRequest.payment_method,
                    DepositRequest.receipt_file_id,
                    DepositRequest.transaction_reference,
                    DepositRequest.status,
                )
                .join(User, User.id == DepositRequest.user_id)
                .where(DepositRequest.id == deposit_id)
            )
        ).one_or_none()
        if row is None:
            return None
        return {
            "id": row.id,
            "telegram_id": row.telegram_id,
            "amount_dzd": row.amount_dzd,
            "payment_method": row.payment_method,
            "receipt_file_id": row.receipt_file_id,
            "transaction_reference": row.transaction_reference,
            "status": row.status,
        }

