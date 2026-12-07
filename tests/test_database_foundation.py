from bot.config import Settings
from bot.db.engine import normalize_database_url, normalize_sync_database_url
from bot.db.models import Base, CatalogService, Order, User, Wallet, WalletLedger


def test_railway_postgres_urls_are_normalized():
    assert normalize_database_url("postgres://user:pass@host/db") == "postgresql+asyncpg://user:pass@host/db"
    assert normalize_database_url("postgresql://user:pass@host/db") == "postgresql+asyncpg://user:pass@host/db"


def test_alembic_uses_explicit_psycopg_sync_driver():
    assert normalize_sync_database_url("postgres://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"
    assert normalize_sync_database_url("postgresql://user:pass@host/db") == "postgresql+psycopg://user:pass@host/db"


def test_non_postgres_database_url_is_rejected():
    try:
        normalize_database_url("mysql://user:pass@host/db")
    except ValueError:
        pass
    else:
        raise AssertionError("non-PostgreSQL URL should be rejected")


def test_core_tables_exist_and_wallet_uses_minor_units():
    expected = {"cr7_users", "cr7_wallets", "cr7_wallet_ledger", "cr7_catalog_services", "cr7_orders", "cr7_audit_log", "cr7_notification_outbox", "cr7_app_settings", "cr7_deposit_requests"}
    assert expected.issubset(set(Base.metadata.tables))
    assert "balance_minor" in Wallet.__table__.columns
    assert Wallet.__table__.c.currency.default.arg == "USD"
    assert "amount_minor" in WalletLedger.__table__.columns
    assert "order_uuid" in Order.__table__.columns
    assert "payment_status" in Order.__table__.columns
    assert "fulfillment_status" in Order.__table__.columns
    assert "notification_status" in Order.__table__.columns
    assert "provider_status" in Order.__table__.columns
    assert "telegram_id" in User.__table__.columns
    assert "payload" in CatalogService.__table__.columns


def test_admin_ids_are_parsed_as_numeric_ids_only():
    settings = Settings(bot_token="test-token", admin_ids="123, invalid, 456, -7, 123")
    assert settings.admin_id_set == {123, 456}


def test_admin_commands_require_positive_decimal_telegram_id():
    from bot.handlers.admin import _parse_target_telegram_id

    assert _parse_target_telegram_id("123456") == 123456
    assert _parse_target_telegram_id(" 123456 ") == 123456
    assert _parse_target_telegram_id("") is None
    assert _parse_target_telegram_id("-123") is None
    assert _parse_target_telegram_id("123 abc") is None



def test_order_status_columns_have_database_constraints():
    constraints = {constraint.name for constraint in Order.__table__.constraints}
    assert "ck_cr7_order_payment_status" in constraints
    assert "ck_cr7_order_fulfillment_status" in constraints
    assert "ck_cr7_order_notification_status" in constraints
