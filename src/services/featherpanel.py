from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from src.config.settings import Settings


class FeatherPanelClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session: aiohttp.ClientSession | None = None

    async def connect(self) -> None:
        timeout = aiohttp.ClientTimeout(total=30)
        self._session = aiohttp.ClientSession(headers=self._headers(), timeout=timeout)

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def get_user_credits(self, feather_user_id: int) -> dict[str, Any]:
        return await self._request("GET", f"/api/admin/billingcore/users/{feather_user_id}/credits")

    async def add_user_credits(self, feather_user_id: int, amount: int) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/admin/billingcore/users/{feather_user_id}/credits/add",
            json={"amount": amount},
        )

    async def search_users(self, query: str, limit: int = 10) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/api/admin/billingcore/users/search",
            params={"query": query, "limit": limit},
        )

    async def search_admin_users(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        data = await self._request(
            "GET",
            "/api/admin/users",
            params={"search": query, "limit": limit},
        )
        users = data.get("users")
        if users is None and isinstance(data.get("data"), dict):
            users = data["data"].get("users")
        if not isinstance(users, list):
            return []
        return [user for user in users if isinstance(user, dict)]

    async def send_user_email(self, feather_user_uuid: str, subject: str, body: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"/api/admin/users/{feather_user_uuid}/send-email",
            json={"subject": subject, "body": body},
        )

    async def get_user_by_external_id(self, external_id: str) -> dict[str, Any] | None:
        try:
            data = await self._request("GET", f"/api/admin/users/external/{external_id}")
            user = data.get("user")
            return user if isinstance(user, dict) else None
        except RuntimeError as exc:
            if "FeatherPanel API error 404" not in str(exc):
                raise

        data = await self._request(
            "GET",
            "/api/admin/users",
            params={"external_id": external_id, "limit": 1},
        )
        users = data.get("users")
        if users is None and isinstance(data.get("data"), dict):
            users = data["data"].get("users")
        if isinstance(users, list) and users:
            user = users[0]
            return user if isinstance(user, dict) else None
        user = data.get("user")
        return user if isinstance(user, dict) else None

    async def get_user_by_discord_id(self, discord_user_id: int) -> dict[str, Any] | None:
        target_id = str(discord_user_id)
        summaries = await self._list_admin_users()
        semaphore = asyncio.Semaphore(10)

        async def load_user(summary: dict[str, Any]) -> dict[str, Any] | None:
            user_uuid = str(summary.get("uuid") or "").strip()
            if not user_uuid:
                return None
            async with semaphore:
                data = await self._request("GET", f"/api/admin/users/{user_uuid}")
            payload = data.get("data") if isinstance(data.get("data"), dict) else data
            user = payload.get("user", payload) if isinstance(payload, dict) else None
            return user if isinstance(user, dict) else None

        details = await asyncio.gather(*(load_user(summary) for summary in summaries))
        matches = [
            user
            for user in details
            if user is not None
            and str(user.get("discord_oauth2_id") or "").strip() == target_id
            and str(user.get("discord_oauth2_linked") or "").lower() == "true"
        ]
        if len(matches) > 1:
            raise RuntimeError("Multiple VoryxHost Control Panel users use this Discord account")
        return matches[0] if matches else None

    async def _list_admin_users(self) -> list[dict[str, Any]]:
        users: list[dict[str, Any]] = []
        page = 1
        while True:
            data = await self._request(
                "GET",
                "/api/admin/users",
                params={"page": page, "limit": 100},
            )
            payload = data.get("data") if isinstance(data.get("data"), dict) else data
            page_users = payload.get("users", []) if isinstance(payload, dict) else []
            if not isinstance(page_users, list):
                break
            users.extend(user for user in page_users if isinstance(user, dict))

            pagination = payload.get("pagination", {}) if isinstance(payload, dict) else {}
            if not isinstance(pagination, dict) or not pagination.get("has_next"):
                break
            page += 1
        return users

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        if self._session is None:
            raise RuntimeError("FeatherPanel client is not connected")

        url = f"{self._settings.featherpanel_base_url}{path}"
        async with self._session.request(method, url, **kwargs) as response:
            try:
                data = await response.json(content_type=None)
            except (aiohttp.ContentTypeError, ValueError):
                data = {"text": await response.text()}
            if response.status >= 400:
                raise RuntimeError(f"FeatherPanel API error {response.status}: {data}")
            if not isinstance(data, dict):
                return {"data": data}
            return data

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self._settings.featherpanel_api_key:
            token = self._settings.featherpanel_api_key
            if self._settings.featherpanel_auth_prefix:
                token = f"{self._settings.featherpanel_auth_prefix} {token}"
            headers[self._settings.featherpanel_auth_header] = token
        return headers
