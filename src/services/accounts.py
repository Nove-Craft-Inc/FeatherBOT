from __future__ import annotations

from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class AccountService:
    def __init__(self, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._db = db
        self._featherpanel = featherpanel

    async def get_linked_account(self, discord_user_id: int) -> dict | None:
        return await self._db.fetch_one(
            "SELECT * FROM linked_accounts WHERE discord_user_id = %s",
            (str(discord_user_id),),
        )

    async def resolve_from_panel(self, discord_user_id: int, discord_username: str) -> dict | None:
        cached = await self.get_linked_account(discord_user_id)
        if cached:
            return cached

        user = await self._find_panel_user_by_discord_id(discord_user_id)
        if user is None:
            return None

        await self._save_linked_account(
            discord_user_id=discord_user_id,
            discord_username=discord_username,
            feather_user_id=int(user["id"]),
            feather_user_uuid=user.get("uuid"),
            feather_username=user.get("username"),
            link_method="panel_discord",
        )
        return await self.get_linked_account(discord_user_id)

    async def link_from_panel_discord(
        self,
        discord_user_id: int,
        discord_username: str,
    ) -> dict:
        existing = await self.get_linked_account(discord_user_id)
        if existing:
            return {"ok": True, "already_linked": True, "account": existing}

        user = await self._featherpanel.get_user_by_discord_id(discord_user_id)
        if user is None:
            return {"ok": False, "reason": "not_found"}

        feather_user_id = user.get("id")
        feather_user_uuid = user.get("uuid")
        if not feather_user_id or not feather_user_uuid:
            return {"ok": False, "reason": "invalid_panel_user"}

        conflict = await self._db.fetch_one(
            "SELECT discord_user_id FROM linked_accounts WHERE feather_user_id = %s",
            (int(feather_user_id),),
        )
        if conflict and conflict["discord_user_id"] != str(discord_user_id):
            return {"ok": False, "reason": "already_linked"}

        await self._save_linked_account(
            discord_user_id=discord_user_id,
            discord_username=discord_username,
            feather_user_id=int(feather_user_id),
            feather_user_uuid=str(feather_user_uuid),
            feather_username=user.get("username"),
            link_method="panel_discord_oauth",
        )
        account = await self.get_linked_account(discord_user_id)
        return {"ok": True, "already_linked": False, "account": account}

    async def _find_panel_user_by_discord_id(self, discord_user_id: int) -> dict | None:
        raw_id = str(discord_user_id)
        candidates = [raw_id, f"discord:{raw_id}", f"discord_{raw_id}"]
        for external_id in candidates:
            user = await self._featherpanel.get_user_by_external_id(external_id)
            if user:
                return user
        return None

    async def _save_linked_account(
        self,
        discord_user_id: int,
        discord_username: str,
        feather_user_id: int,
        feather_user_uuid: str | None,
        feather_username: str | None = None,
        link_method: str = "panel_discord",
    ) -> None:
        await self._db.execute(
            "DELETE FROM linked_accounts WHERE discord_user_id = %s OR feather_user_id = %s",
            (str(discord_user_id), feather_user_id),
        )
        await self._db.execute(
            """
            INSERT INTO linked_accounts (
              discord_user_id, discord_username, feather_user_id, feather_user_uuid, feather_username, link_method
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                str(discord_user_id),
                discord_username,
                feather_user_id,
                feather_user_uuid,
                feather_username,
                link_method,
            ),
        )
