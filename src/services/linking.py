from __future__ import annotations

import hashlib
import html
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from string import Template

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class LinkService:
    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._template = Path("templates/link_confirmation.html")

    async def request_link(
        self,
        discord_user_id: int,
        discord_username: str,
        panel_username: str,
        maintenance_mode: bool = False,
    ) -> dict:
        users = await self._find_matching_users(panel_username)
        if not users:
            return {"ok": False, "reason": "not_found"}
        if len(users) > 1:
            return {"ok": False, "reason": "ambiguous", "count": len(users)}

        user = users[0]
        feather_user_id = user.get("id")
        feather_user_uuid = user.get("uuid")
        if not feather_user_id or not feather_user_uuid:
            return {"ok": False, "reason": "invalid_panel_user"}

        existing = await self._db.fetch_one(
            "SELECT discord_user_id FROM linked_accounts WHERE feather_user_id = %s",
            (int(feather_user_id),),
        )
        if existing and existing["discord_user_id"] != str(discord_user_id):
            return {"ok": False, "reason": "already_linked"}

        feather_username = str(user.get("username") or panel_username)
        if maintenance_mode and str(discord_user_id) in self._settings.link_bypass_discord_ids:
            await self._save_verified_link(
                {
                    "discord_user_id": str(discord_user_id),
                    "discord_username": discord_username,
                    "feather_user_id": int(feather_user_id),
                    "feather_user_uuid": str(feather_user_uuid),
                    "feather_username": feather_username,
                },
                link_method="bypass",
            )
            return {"ok": True, "bypass": True, "feather_username": feather_username}

        token = secrets.token_urlsafe(32)
        token_hash = self._hash_token(token)
        expires_at = datetime.now(UTC) + timedelta(minutes=30)
        await self._expire_pending_requests(str(discord_user_id), int(feather_user_id))
        await self._db.execute(
            """
            INSERT INTO link_requests (
              discord_user_id, discord_username, feather_user_id, feather_user_uuid,
              feather_username, token_hash, expires_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(discord_user_id),
                discord_username,
                int(feather_user_id),
                str(feather_user_uuid),
                feather_username,
                token_hash,
                expires_at.replace(tzinfo=None),
            ),
        )

        confirm_url = f"{self._settings.bot_public_url}/callbacks/link-confirm?token={token}"
        body = self._render_email(
            discord_username=discord_username,
            feather_username=feather_username,
            confirm_url=confirm_url,
            expires_at=expires_at.strftime("%Y-%m-%d %H:%M UTC"),
        )
        await self._featherpanel.send_user_email(
            str(feather_user_uuid),
            "Confirma tu vinculacion con FEATHERBOT",
            body,
        )
        return {"ok": True, "feather_username": feather_username}

    async def confirm_token(self, token: str) -> dict:
        if not token:
            return {"ok": False, "reason": "missing_token"}

        token_hash = self._hash_token(token)
        request = await self._db.fetch_one(
            """
            SELECT * FROM link_requests
            WHERE token_hash = %s AND status = 'pending'
            LIMIT 1
            """,
            (token_hash,),
        )
        if not request:
            return {"ok": False, "reason": "not_found"}

        expires_at = request["expires_at"]
        if expires_at < datetime.utcnow():
            await self._db.execute(
                "UPDATE link_requests SET status = 'expired' WHERE id = %s",
                (int(request["id"]),),
            )
            return {"ok": False, "reason": "expired"}

        await self._save_verified_link(request)
        await self._db.execute(
            """
            UPDATE link_requests
            SET status = 'confirmed', confirmed_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (int(request["id"]),),
        )
        return {
            "ok": True,
            "discord_username": request["discord_username"],
            "feather_username": request["feather_username"],
        }

    async def _find_matching_users(self, panel_username: str) -> list[dict]:
        users = await self._featherpanel.search_admin_users(panel_username, limit=5)
        normalized = panel_username.casefold()
        exact = [
            user
            for user in users
            if str(user.get("username") or "").casefold() == normalized
        ]
        return exact or users

    async def _expire_pending_requests(self, discord_user_id: str, feather_user_id: int) -> None:
        await self._db.execute(
            """
            UPDATE link_requests
            SET status = 'expired'
            WHERE status = 'pending' AND (discord_user_id = %s OR feather_user_id = %s)
            """,
            (discord_user_id, feather_user_id),
        )

    async def _save_verified_link(self, request: dict, link_method: str = "email_confirmed") -> None:
        await self._db.execute(
            "DELETE FROM linked_accounts WHERE discord_user_id = %s OR feather_user_id = %s",
            (request["discord_user_id"], int(request["feather_user_id"])),
        )
        await self._db.execute(
            """
            INSERT INTO linked_accounts (
              discord_user_id, discord_username, feather_user_id, feather_user_uuid,
              feather_username, verified_at, link_method
            )
            VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP, %s)
            """,
            (
                request["discord_user_id"],
                request["discord_username"],
                int(request["feather_user_id"]),
                request["feather_user_uuid"],
                request["feather_username"],
                link_method,
            ),
        )

    def _render_email(self, **variables: str) -> str:
        template = self._template.read_text(encoding="utf-8")
        escaped = {key: html.escape(value, quote=True) for key, value in variables.items()}
        escaped["confirm_url"] = variables["confirm_url"]
        return Template(template.replace("{{", "${").replace("}}", "}")).safe_substitute(escaped)

    def _hash_token(self, token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
