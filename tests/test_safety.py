import asyncio
import hashlib
import hmac
import re
from unittest.mock import patch

from bot.services.s7sh_client import S7SHClient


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
