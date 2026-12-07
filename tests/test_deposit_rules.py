from decimal import Decimal

from bot.db.models import Base, DepositRequest, Wallet
from bot.services.deposit_rules import (
    format_usd_minor,
    method_minimum_dzd,
    normalize_payment_method,
    parse_exchange_rate,
    parse_positive_dzd_amount,
    parse_usd_minor,
    quote_usd_minor,
)


def test_deposit_tables_and_usd_wallet_defaults_are_registered():
    expected = {"cr7_app_settings", "cr7_deposit_requests"}
    assert expected.issubset(set(Base.metadata.tables))
    assert Wallet.__table__.c.currency.default.arg == "USD"
    assert "ck_cr7_deposit_method" in {
        item.name for item in DepositRequest.__table__.constraints
    }
    assert "ck_cr7_deposit_status" in {
        item.name for item in DepositRequest.__table__.constraints
    }


def test_only_approved_deposit_methods_are_normalized():
    assert normalize_payment_method("OxaPay") == "oxapay"
    assert normalize_payment_method("BINANCE") == "binance"
    assert normalize_payment_method("Bybit") == "bybit"
    assert normalize_payment_method("CCP") == "ccp"
    assert normalize_payment_method("BaridiMob") == "baridimob"
    assert normalize_payment_method("بريدي موب") == "baridimob"
    assert normalize_payment_method("PayPal") is None


def test_dzd_amount_validation_and_ccp_baridimob_minimum():
    assert parse_positive_dzd_amount("500") == 500
    assert parse_positive_dzd_amount("0") is None
    assert parse_positive_dzd_amount("-500") is None
    assert parse_positive_dzd_amount("5.5") is None
    assert parse_positive_dzd_amount("9223372036854775808") is None
    assert method_minimum_dzd("ccp") == 500
    assert method_minimum_dzd("baridimob") == 500
    assert method_minimum_dzd("binance") == 1


def test_dzd_to_usd_conversion_uses_integer_cents_and_saved_rate():
    rate = parse_exchange_rate("250")
    assert rate == Decimal("250.0000")
    assert quote_usd_minor(500, rate) == 200
    assert quote_usd_minor(1000, rate) == 400
    assert quote_usd_minor(125, Decimal("250")) == 50
    assert format_usd_minor(200) == "2.00 USD"


def test_exchange_rate_rejects_zero_negative_and_non_finite_values():
    for value in ("0", "-1", "NaN", "Infinity", "not-a-rate", "0.00000000001"):
        try:
            parse_exchange_rate(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid rate accepted: {value}")


def test_admin_adjustment_amount_must_be_positive_usd_with_two_decimals():
    assert parse_usd_minor("2") == 200
    assert parse_usd_minor("2.35") == 235
    assert parse_usd_minor("0") is None
    assert parse_usd_minor("-1") is None
    assert parse_usd_minor("1.001") is None
    assert parse_usd_minor("NaN") is None
    assert parse_usd_minor("92233720368547758.08") is None


def test_wallet_reconciliation_is_read_only_and_compares_full_ledger_totals():
    import inspect

    from bot.db import repositories

    assert callable(repositories.get_wallet_ledger_reconciliation)
    source = inspect.getsource(repositories.get_wallet_ledger_reconciliation)
    assert "func.sum(WalletLedger.amount_minor)" in source
    assert "Wallet.balance_minor" in source
    assert "Wallet.held_minor" in source
    assert "WalletLedger.currency != \"USD\"" in source
    assert "mismatch_count" in source
    assert "session.begin()" not in source
    assert "Wallet.balance_minor =" not in source
    assert "WalletLedger(" not in source
