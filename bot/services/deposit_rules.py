"""Pure validation and integer-minor-unit conversion for CR7-DZ deposits."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

PAYMENT_METHODS = {
    "oxapay": "OxaPay",
    "binance": "Binance",
    "bybit": "Bybit",
    "ccp": "CCP",
    "baridimob": "BaridiMob",
}
METHOD_ALIASES = {
    "oxapay": "oxapay",
    "oxa": "oxapay",
    "binance": "binance",
    "bybit": "bybit",
    "ccp": "ccp",
    "baridimob": "baridimob",
    "baridi": "baridimob",
    "بريدي موب": "baridimob",
    "بريدي": "baridimob",
    "سي سي بي": "ccp",
}


def normalize_payment_method(value: str) -> str | None:
    return METHOD_ALIASES.get(value.strip().lower())


def parse_positive_dzd_amount(value: str) -> int | None:
    raw = value.strip()
    if not raw.isdecimal():
        return None
    amount = int(raw)
    if amount <= 0 or amount > 9_223_372_036_854_775_807:
        return None
    return amount


def parse_exchange_rate(value: str | Decimal) -> Decimal:
    try:
        rate = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        raise ValueError("سعر الصرف غير صالح") from None
    if not rate.is_finite() or rate <= 0 or rate > Decimal("1000000"):
        raise ValueError("سعر الصرف يجب أن يكون رقمًا موجبًا صالحًا")
    normalized = rate.quantize(Decimal("0.0001"))
    if normalized <= 0:
        raise ValueError("سعر الصرف صغير جدًا بعد التقريب")
    return normalized


def quote_usd_minor(amount_dzd: int, rate_dzd_per_usd: Decimal) -> int:
    if amount_dzd <= 0:
        raise ValueError("المبلغ بالدينار يجب أن يكون موجبًا")
    if not rate_dzd_per_usd.is_finite() or rate_dzd_per_usd <= 0:
        raise ValueError("سعر الصرف غير صالح")
    value = (Decimal(amount_dzd) * Decimal(100) / rate_dzd_per_usd)
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_usd_minor(value: str) -> int | None:
    try:
        amount = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    cents = amount * Decimal(100)
    if cents != cents.to_integral_value() or cents > Decimal(9_223_372_036_854_775_807):
        return None
    return int(cents)


def format_usd_minor(amount_minor: int) -> str:
    whole, fraction = divmod(int(amount_minor), 100)
    return f"{whole:,}.{fraction:02d} USD"


def method_minimum_dzd(method: str) -> int:
    return 500 if method in {"ccp", "baridimob"} else 1
