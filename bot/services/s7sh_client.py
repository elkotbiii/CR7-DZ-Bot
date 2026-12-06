"""S7SH API client placeholder.

Live order creation is intentionally not implemented in the initial scaffold.
Implement request signing and read-only endpoints first, then TEST endpoints.
"""


class S7SHClient:
    def __init__(self, base_url: str, api_key: str, hmac_secret: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.hmac_secret = hmac_secret

    async def get_profile(self):
        raise NotImplementedError("S7SH read-only API integration is the next implementation step.")

    async def list_all_services(self):
        raise NotImplementedError("Paginated service synchronization is not implemented yet.")

    async def create_live_order(self, *args, **kwargs):
        raise RuntimeError("Live S7SH orders are disabled until explicit approval and verification.")
