from __future__ import annotations

import json
from asyncio import Lock
from typing import Any

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class VoiceRewardService:
    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[str, Lock] = {}

    async def record_minute(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        channel_id: int,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        lock = self._locks.setdefault(discord_user_id, Lock())
        async with lock:
            return await self._record_minute_locked(linked_account, guild_id, channel_id)

    async def get_progress(self, discord_user_id: int) -> dict[str, Any]:
        stats = await self._get_or_create_stats(str(discord_user_id))
        minutes = int(stats["valid_voice_minutes"])
        level = self._level_for_minutes(minutes)
        batch = self._settings.voice_reward_batch_minutes
        next_level = min(level + 1, self._settings.voice_reward_max_level)
        level_floor = self._minutes_required_for_level(level)
        next_level_at = self._minutes_required_for_level(next_level)
        level_size = max(next_level_at - level_floor, 1)
        level_progress = min(max(minutes - level_floor, 0), level_size)
        is_max_level = level >= self._settings.voice_reward_max_level
        return {
            "valid_voice_minutes": minutes,
            "level": level,
            "next_level": next_level,
            "reward_amount": self._reward_amount(level),
            "minutes_until_reward": self._minutes_until_reward(minutes),
            "batch_minutes": batch,
            "level_size_minutes": level_size,
            "level_progress": level_progress,
            "minutes_until_level": 0 if is_max_level else max(next_level_at - minutes, 0),
            "level_percent": 100 if is_max_level else int((level_progress / level_size) * 100),
            "is_max_level": is_max_level,
        }

    async def add_xp(
        self,
        discord_user_id: int,
        amount: int,
        guild_id: int,
        channel_id: int,
    ) -> dict[str, Any]:
        discord_user_id_str = str(discord_user_id)
        lock = self._locks.setdefault(discord_user_id_str, Lock())
        async with lock:
            stats = await self._get_or_create_stats(discord_user_id_str)
            new_minutes = int(stats["valid_voice_minutes"]) + amount
            new_level = self._level_for_minutes(new_minutes)
            rewarded_batches = new_minutes // self._settings.voice_reward_batch_minutes
            await self._db.execute(
                """
                UPDATE voice_reward_stats
                SET valid_voice_minutes = %s,
                    level = %s,
                    rewarded_batches = %s
                WHERE discord_user_id = %s
                """,
                (new_minutes, new_level, rewarded_batches, discord_user_id_str),
            )
            await self._db.execute(
                """
                INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
                VALUES (%s, %s, %s, 'admin_voice_xp', %s)
                """,
                (discord_user_id_str, str(guild_id), str(channel_id), amount),
            )
            return await self.get_progress(discord_user_id)

    async def _record_minute_locked(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        channel_id: int,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        stats = await self._get_or_create_stats(discord_user_id)
        previous_minutes = int(stats["valid_voice_minutes"])
        previous_batches = int(stats["rewarded_batches"])
        new_minutes = previous_minutes + 1
        new_level = self._level_for_minutes(new_minutes)

        await self._db.execute(
            """
            UPDATE voice_reward_stats
            SET valid_voice_minutes = %s,
                level = %s,
                last_counted_at = CURRENT_TIMESTAMP
            WHERE discord_user_id = %s
            """,
            (new_minutes, new_level, discord_user_id),
        )
        await self._db.execute(
            """
            INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
            VALUES (%s, %s, %s, 'voice_minute_valid', 1)
            """,
            (discord_user_id, str(guild_id), str(channel_id)),
        )

        target_batches = new_minutes // self._settings.voice_reward_batch_minutes
        due_batches = target_batches - previous_batches
        if due_batches <= 0:
            return {
                "counted": True,
                "rewarded": False,
                "valid_voice_minutes": new_minutes,
                "level": new_level,
                "minutes_until_reward": self._minutes_until_reward(new_minutes),
            }

        amount = self._reward_amount(new_level) * due_batches
        ledger_id = await self._create_pending_ledger(
            discord_user_id,
            int(linked_account["feather_user_id"]),
            amount,
            f"Voice reward level {new_level}, batch {target_batches}",
        )
        try:
            response = await self._featherpanel.add_user_credits(
                int(linked_account["feather_user_id"]),
                amount,
            )
        except Exception as exc:
            await self._mark_ledger_failed(ledger_id, str(exc))
            raise

        await self._mark_ledger_sent(ledger_id, response)
        await self._db.execute(
            "UPDATE voice_reward_stats SET rewarded_batches = %s WHERE discord_user_id = %s",
            (target_batches, discord_user_id),
        )
        return {
            "counted": True,
            "rewarded": True,
            "amount": amount,
            "valid_voice_minutes": new_minutes,
            "level": new_level,
            "minutes_until_reward": self._minutes_until_reward(new_minutes),
        }

    async def _get_or_create_stats(self, discord_user_id: str) -> dict[str, Any]:
        stats = await self._db.fetch_one(
            "SELECT * FROM voice_reward_stats WHERE discord_user_id = %s",
            (discord_user_id,),
        )
        if stats:
            return stats
        await self._db.execute(
            "INSERT INTO voice_reward_stats (discord_user_id) VALUES (%s)",
            (discord_user_id,),
        )
        created = await self._db.fetch_one(
            "SELECT * FROM voice_reward_stats WHERE discord_user_id = %s",
            (discord_user_id,),
        )
        if created is None:
            raise RuntimeError("Could not create voice reward stats")
        return created

    def _level_for_minutes(self, minutes: int) -> int:
        level = 0
        while (
            level < self._settings.voice_reward_max_level
            and minutes >= self._minutes_required_for_level(level + 1)
        ):
            level += 1
        return level

    def _minutes_required_for_level(self, level: int) -> int:
        early_thresholds = [0, 15, 45, 90, 150]
        if level < len(early_thresholds):
            return early_thresholds[level]
        extra_level = level - (len(early_thresholds) - 1)
        return early_thresholds[-1] + extra_level * self._settings.voice_level_size_minutes

    def _reward_amount(self, level: int) -> int:
        return self._settings.voice_reward_base_coins + (
            min(level, self._settings.voice_reward_max_level)
            * self._settings.voice_reward_coins_per_level
        )

    def _minutes_until_reward(self, minutes: int) -> int:
        remainder = minutes % self._settings.voice_reward_batch_minutes
        if remainder == 0:
            return self._settings.voice_reward_batch_minutes
        return self._settings.voice_reward_batch_minutes - remainder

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
            VALUES (%s, %s, 'voice_activity', %s, %s)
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
