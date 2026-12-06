"""Read-only S7SH Client API v1 integration.

Only /profile and paginated /services are enabled here. No financial endpoints
are implemented. HMAC follows the six-line S7SH-HMAC-V1 canonical format.
"""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx


class S7SHError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


class S7SHClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        hmac_secret: str | None = None,
        *,
        timeout: float = 20.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.hmac_secret = hmac_secret
        self.timeout = timeout
        parsed = urlsplit(self.base_url)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValueError("S7SH base URL must use HTTPS")

    def _headers(self, method: str, path_and_query: str, body: bytes = b"") -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }
        if body:
            headers["Content-Type"] = "application/json"
        if self.hmac_secret:
            timestamp = str(int(time.time()))
            nonce = str(uuid.uuid4())
            body_hash = hashlib.sha256(body).hexdigest()
            canonical = "\n".join((
                "S7SH-HMAC-V1",
                method.upper(),
                path_and_query,
                timestamp,
                nonce,
                body_hash,
            ))
            digest = hmac.new(
                self.hmac_secret.encode("utf-8"),
                canonical.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            headers.update({
                "X-S7SH-Timestamp": timestamp,
                "X-S7SH-Nonce": nonce,
                "X-S7SH-Signature": f"sha256={digest}",
            })
        return headers

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        query = urlencode(params or {})
        path_and_query = path + (f"?{query}" if query else "")
        url = self.base_url + path_and_query
        headers = self._headers("GET", path_and_query)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=False) as client:
                response = await client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise S7SHError(f"تعذر الاتصال بـ S7SH: {exc}") from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise S7SHError("استجابة S7SH ليست JSON صالحًا", status_code=response.status_code) from exc

        if not response.is_success or not isinstance(payload, dict) or payload.get("success") is not True:
            code = payload.get("code") if isinstance(payload, dict) else None
            message = payload.get("message") if isinstance(payload, dict) else None
            raise S7SHError(
                str(message or f"فشل S7SH HTTP {response.status_code}"),
                status_code=response.status_code,
                code=str(code) if code else None,
            )
        return payload

    async def get_profile(self) -> dict[str, Any]:
        payload = await self._get("/profile")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise S7SHError("استجابة الملف الشخصي لا تحتوي data صالحة")
        return data

    async def list_services_page(self, page: int = 1, per_page: int = 50) -> dict[str, Any]:
        if page < 1 or not 1 <= per_page <= 100:
            raise ValueError("Invalid pagination values")
        payload = await self._get("/services", {"page": page, "per_page": per_page})
        data = payload.get("data")
        meta = payload.get("meta") or {}
        if not isinstance(data, list) or not isinstance(meta, dict):
            raise S7SHError("تنسيق كتالوج الخدمات غير متوافق مع API v1")
        return {"services": data, "meta": meta}

    async def list_all_services(self, per_page: int = 50) -> list[dict[str, Any]]:
        first = await self.list_services_page(1, per_page)
        services = list(first["services"])
        last_page = int(first["meta"].get("last_page") or 1)
        if last_page > 1000:
            raise S7SHError("عدد صفحات الخدمات يتجاوز الحد الوقائي")
        for page in range(2, last_page + 1):
            result = await self.list_services_page(page, per_page)
            services.extend(result["services"])
        return services

    async def create_live_order(self, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError("Live S7SH orders are disabled until explicit approval and verification.")

    async def create_test_order(self, *args: Any, **kwargs: Any) -> None:
        raise RuntimeError("S7SH TEST orders are not enabled in this read-only stage.")
