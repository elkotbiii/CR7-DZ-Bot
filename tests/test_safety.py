import asyncio
import hashlib
import hmac
import re
from unittest.mock import patch

from bot.services.s7sh_client import S7SHClient
from bot.handlers.menu import is_catalog_service_visible
from bot.keyboards.catalog import service_keyboard


def test_live_order_creation_is_disabled():
    client = S7SHClient("https://api.s7shapp.com/api/client/v1", "not-a-real-key")
    try:
        asyncio.run(client.create_live_order())
    except RuntimeError as exc:
        assert "disabled" in str(exc)
    else:
        raise AssertionError("Live order creation must remain disabled.")


def test_test_order_creation_is_disabled():
    client = S7SHClient("https://api.s7shapp.com/api/client/v1", "not-a-real-key")
    try:
        asyncio.run(client.create_test_order())
    except RuntimeError as exc:
        assert "not enabled" in str(exc)
    else:
        raise AssertionError("TEST orders must remain disabled until the next reviewed stage.")


def test_hmac_canonical_signature_format():
    secret = "a" * 64
    client = S7SHClient("https://api.s7shapp.com/api/client/v1", "key", secret)
    with patch("bot.services.s7sh_client.time.time", return_value=1_800_000_000):
        headers = client._headers("GET", "/profile")
    nonce = headers["X-S7SH-Nonce"]
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", nonce)
    body_hash = hashlib.sha256(b"").hexdigest()
    canonical = "\n".join(("S7SH-HMAC-V1", "GET", "/profile", "1800000000", nonce, body_hash))
    expected = hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    assert headers["X-S7SH-Signature"] == f"sha256={expected}"
    assert headers["Authorization"] == "Bearer key"


def test_base_url_must_use_https():
    try:
        S7SHClient("http://example.com/api/client/v1", "key")
    except ValueError as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("Non-HTTPS API URL must be rejected.")


def test_catalog_keyboard_uses_callback_ids_only():
    keyboard = service_keyboard([
        {"id": 45, "name": "Free Fire"},
        {"name": "Missing id"},
        {"id": "x" * 60, "name": "Too long"},
    ])
    assert keyboard is not None
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 1
    assert buttons[0].callback_data == "svc:45"
    assert buttons[0].text == "📦 Free Fire"


def test_catalog_keyboard_returns_none_for_empty_catalog():
    assert service_keyboard([]) is None


def test_catalog_requires_explicit_available_and_orderable_flags():
    assert is_catalog_service_visible({"id": 1, "is_available": True, "api_orderable": True})
    assert not is_catalog_service_visible({"id": 2, "is_available": True})
    assert not is_catalog_service_visible({"id": 3, "api_orderable": True})
    assert not is_catalog_service_visible({"id": 4, "is_available": False, "api_orderable": True})
    assert not is_catalog_service_visible({"id": 5, "is_available": True, "api_orderable": False})
    assert not is_catalog_service_visible(None)
    assert not is_catalog_service_visible("malformed")


def test_catalog_visibility_rejects_truthy_non_boolean_values():
    assert not is_catalog_service_visible({"id": 6, "is_available": "true", "api_orderable": True})
    assert not is_catalog_service_visible({"id": 7, "is_available": 1, "api_orderable": True})
