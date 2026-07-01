from __future__ import annotations

import json
from asyncio import Lock
from datetime import datetime, timezone
from typing import Any

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class BoostRewardService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        featherpanel: FeatherPanelClient,
    ) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[str, Lock] = {}

    async def reward_boost(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        boosted_at: datetime,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        event_time = self._naive_utc(boosted_at)
        event_key = f"{guild_id}:{discord_user_id}:{event_time.isoformat()}"
        lock = self._locks.setdefault(event_key, Lock())
        async with lock:
            return await self._reward_boost_locked(
                linked_account,
                guild_id,
                event_time,
            )

    async def _reward_boost_locked(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        boosted_at: datetime,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        inserted = await self._db.execute(
            """
            INSERT IGNORE INTO boost_rewards (
              guild_id, discord_user_id, feather_user_id, boosted_at
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                str(guild_id),
                discord_user_id,
                int(linked_account["feather_user_id"]),
                boosted_at,
            ),
        )
        if not inserted:
            return {"rewarded": False, "reason": "already_rewarded"}

        amount = self._settings.boost_reward_amount
        ledger_id = await self._db.insert(
            """
            INSERT INTO credit_ledger (
              discord_user_id, feather_user_id, source, amount, reason
            )
            VALUES (%s, %s, 'server_boost', %s, %s)
            """,
            (
                discord_user_id,
                int(linked_account["feather_user_id"]),
                amount,
                f"Discord server boost in guild {guild_id}",
            ),
        )
        try:
            response = await self._featherpanel.add_user_credits(
                int(linked_account["feather_user_id"]),
                amount,
            )
        except Exception as exc:
            error = json.dumps({"error": str(exc)[:500]}, ensure_ascii=True)
            await self._db.execute(
                """
                UPDATE credit_ledger
                SET status = 'failed', feather_response = %s
                WHERE id = %s
                """,
                (error, ledger_id),
            )
            await self._db.execute(
                """
                UPDATE boost_rewards
                SET ledger_id = %s, status = 'failed'
                WHERE guild_id = %s AND discord_user_id = %s AND boosted_at = %s
                """,
                (ledger_id, str(guild_id), discord_user_id, boosted_at),
            )
            raise

        await self._db.execute(
            """
            UPDATE credit_ledger
            SET status = 'sent', feather_response = %s, sent_at = UTC_TIMESTAMP()
            WHERE id = %s
            """,
            (json.dumps(response, ensure_ascii=True), ledger_id),
        )
        await self._db.execute(
            """
            UPDATE boost_rewards
            SET ledger_id = %s, status = 'sent', rewarded_at = UTC_TIMESTAMP()
            WHERE guild_id = %s AND discord_user_id = %s AND boosted_at = %s
            """,
            (ledger_id, str(guild_id), discord_user_id, boosted_at),
        )
        return {"rewarded": True, "amount": amount}

    @staticmethod
    def _naive_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc).replace(tzinfo=None)
