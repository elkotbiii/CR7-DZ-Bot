from bot.services.s7sh_client import S7SHClient


def test_live_order_creation_is_disabled():
    client = S7SHClient("https://api.s7shapp.com/api/client/v1", "not-a-real-key")
    try:
        import asyncio
        asyncio.run(client.create_live_order())
    except RuntimeError as exc:
        assert "disabled" in str(exc)
    else:
        raise AssertionError("Live order creation must remain disabled.")
