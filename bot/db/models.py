"""Persistent data models. Monetary values use integer minor units only."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "cr7_users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    first_name: Mapped[str | None] = mapped_column(String(128))
    language_code: Mapped[str | None] = mapped_column(String(16))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    wallet: Mapped[Wallet] = relationship(back_populates="user", uselist=False)


class Wallet(Base):
    __tablename__ = "cr7_wallets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cr7_users.id", ondelete="CASCADE"), unique=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD", server_default="USD", nullable=False)
    balance_minor: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    held_minor: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    user: Mapped[User] = relationship(back_populates="wallet")


class WalletLedger(Base):
    __tablename__ = "cr7_wallet_ledger"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("cr7_wallets.id", ondelete="RESTRICT"), index=True)
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(128), unique=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CatalogService(Base):
    __tablename__ = "cr7_catalog_services"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    api_orderable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Order(Base):
    __tablename__ = "cr7_orders"
    __table_args__ = (
        UniqueConstraint("merchant_order_ref", "merchant_item_ref", name="uq_cr7_order_merchant_item"),
        CheckConstraint(
            "payment_status IN ('unpaid', 'pending', 'paid', 'refund_pending', 'refunded', 'refund_failed', 'disputed')",
            name="ck_cr7_order_payment_status",
        ),
        CheckConstraint(
            "fulfillment_status IN ('not_started', 'pending', 'processing', 'completed', 'rejected', 'failed', 'awaiting_provider_review')",
            name="ck_cr7_order_fulfillment_status",
        ),
        CheckConstraint(
            "notification_status IN ('pending', 'sent', 'failed')",
            name="ck_cr7_order_notification_status",
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cr7_users.id", ondelete="RESTRICT"), index=True)
    order_uuid: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    merchant_order_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    merchant_item_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    service_id: Mapped[str] = mapped_column(String(96), nullable=False)
    # Legacy aggregate status retained for compatibility; never use it to infer payment or delivery.
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False)
    payment_status: Mapped[str] = mapped_column(String(32), default="unpaid", server_default="unpaid", nullable=False)
    fulfillment_status: Mapped[str] = mapped_column(String(40), default="not_started", server_default="not_started", nullable=False)
    notification_status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending", nullable=False)
    provider_status: Mapped[str | None] = mapped_column(String(64))
    provider_order_id: Mapped[str | None] = mapped_column(String(128))
    estimated_completion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    total_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(8), default="DZD", nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    response_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AuditLog(Base):
    __tablename__ = "cr7_audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    actor_telegram_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(64))
    target_id: Mapped[str | None] = mapped_column(String(128))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class NotificationOutbox(Base):
    """Durable Telegram delivery attempts; event_key prevents duplicate enqueueing."""
    __tablename__ = "cr7_notification_outbox"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_cr7_notification_event_key"),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'failed', 'unknown')",
            name="ck_cr7_notification_status",
        ),
        CheckConstraint(
            "(order_id IS NOT NULL AND deposit_id IS NULL) OR "
            "(order_id IS NULL AND deposit_id IS NOT NULL)",
            name="ck_cr7_notification_one_source",
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("cr7_orders.id", ondelete="RESTRICT"), index=True, nullable=True
    )
    deposit_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "cr7_deposit_requests.id",
            ondelete="RESTRICT",
            name="fk_cr7_notification_outbox_deposit_id_cr7_deposit_requests",
        ), index=True, nullable=True
    )
    event_key: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), default="pending", server_default="pending", nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

class AppSetting(Base):
    """Small database-backed settings that administrators may change with audit."""
    __tablename__ = "cr7_app_settings"
    key: Mapped[str] = mapped_column(String(96), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class DepositRequest(Base):
    """Customer funding request; wallet credit occurs only on admin approval."""
    __tablename__ = "cr7_deposit_requests"
    __table_args__ = (
        CheckConstraint(
            "payment_method IN ('oxapay', 'binance', 'bybit', 'ccp', 'baridimob')",
            name="ck_cr7_deposit_method",
        ),
        CheckConstraint(
            "status IN ('awaiting_receipt', 'awaiting_admin', 'approved', 'rejected')",
            name="ck_cr7_deposit_status",
        ),
        CheckConstraint("amount_dzd > 0", name="ck_cr7_deposit_amount_positive"),
        CheckConstraint("quoted_credit_minor > 0", name="ck_cr7_deposit_quote_positive"),
        CheckConstraint(
            "approved_credit_minor IS NULL OR approved_credit_minor > 0",
            name="ck_cr7_deposit_approved_positive",
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("cr7_users.id", ondelete="RESTRICT"), index=True)
    payment_method: Mapped[str] = mapped_column(String(16), nullable=False)
    amount_dzd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    exchange_rate: Mapped[str] = mapped_column(String(32), nullable=False)
    quoted_credit_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    approved_credit_minor: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(
        String(24), index=True, default="awaiting_receipt", server_default="awaiting_receipt", nullable=False
    )
    transaction_reference: Mapped[str | None] = mapped_column(String(180))
    receipt_file_id: Mapped[str | None] = mapped_column(String(255))
    receipt_file_unique_id: Mapped[str | None] = mapped_column(String(255))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    reviewed_by_telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

