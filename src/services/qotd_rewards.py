from __future__ import annotations

import json
from asyncio import Lock
from typing import Any

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class QotdRewardService:
    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[str, Lock] = {}

    async def reward_participation(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        thread_id: int,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        thread_id_str = str(thread_id)
        lock = self._locks.setdefault(f"{thread_id_str}:{discord_user_id}", Lock())
        async with lock:
            return await self._reward_participation_locked(linked_account, guild_id, thread_id_str)

    async def _reward_participation_locked(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        thread_id: str,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        feather_user_id = int(linked_account["feather_user_id"])

        existing = await self._db.fetch_one(
            "SELECT status FROM qotd_rewards WHERE thread_id = %s AND discord_user_id = %s",
            (thread_id, discord_user_id),
        )
        if existing and existing["status"] == "sent":
            return {"rewarded": False, "reason": "already_rewarded"}

        if not existing:
            inserted = await self._db.execute(
                """
                INSERT IGNORE INTO qotd_rewards (thread_id, discord_user_id, feather_user_id)
                VALUES (%s, %s, %s)
                """,
                (thread_id, discord_user_id, feather_user_id),
            )
            if not inserted:
                return {"rewarded": False, "reason": "already_processing"}

        amount = self._settings.qotd_reward_amount
        ledger_id = await self._create_pending_ledger(
            discord_user_id,
            feather_user_id,
            amount,
            f"QOTD participation in thread {thread_id}",
        )
        try:
            response = await self._featherpanel.add_user_credits(feather_user_id, amount)
        except Exception as exc:
            await self._mark_ledger_failed(ledger_id, str(exc))
            await self._db.execute(
                "DELETE FROM qotd_rewards WHERE thread_id = %s AND discord_user_id = %s AND status <> 'sent'",
                (thread_id, discord_user_id),
            )
            raise

        await self._mark_ledger_sent(ledger_id, response)
        await self._db.execute(
            """
            UPDATE qotd_rewards
            SET ledger_id = %s,
                status = 'sent',
                rewarded_at = CURRENT_TIMESTAMP
            WHERE thread_id = %s AND discord_user_id = %s
            """,
            (ledger_id, thread_id, discord_user_id),
        )
        await self._db.execute(
            """
            INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
            VALUES (%s, %s, %s, 'qotd_participation', 1)
            """,
            (discord_user_id, str(guild_id), thread_id),
        )
        return {"rewarded": True, "amount": amount}

    async def _create_pending_ledger(
        self,
        discord_user_id: str,
        feather_user_id: int,
        amount: int,
        reason: str,
    ) -> int:
        return await self._db.insert(
            """
            INSERT INTO credit_ledger (discord_user_id, feather_user_id, source, amount, reason)
            VALUES (%s, %s, 'qotd', %s, %s)
            """,
            (discord_user_id, feather_user_id, amount, reason),
        )

    async def _mark_ledger_sent(self, ledger_id: int, response: dict[str, Any]) -> None:
        await self._db.execute(
            """
            UPDATE credit_ledger
            SET status = 'sent', feather_response = %s, sent_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (json.dumps(response, ensure_ascii=True), ledger_id),
        )

    async def _mark_ledger_failed(self, ledger_id: int, error: str) -> None:
        await self._db.execute(
            """
            UPDATE credit_ledger
            SET status = 'failed', feather_response = %s
            WHERE id = %s
            """,
            (json.dumps({"error": error[:500]}, ensure_ascii=True), ledger_id),
        )
