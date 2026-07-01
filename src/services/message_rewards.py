from __future__ import annotations

import json
from asyncio import Lock
from typing import Any

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class MessageRewardService:
    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[str, Lock] = {}

    async def record_message(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        channel_id: int,
        content: str,
        has_recent_peer: bool,
        maintenance_mode: bool = False,
    ) -> dict[str, Any]:
        discord_user_id = str(linked_account["discord_user_id"])
        lock = self._locks.setdefault(discord_user_id, Lock())
        async with lock:
            return await self._record_message_locked(linked_account, guild_id, channel_id, content)

    async def get_progress(self, discord_user_id: int) -> dict[str, Any]:
        stats = await self._get_or_create_stats(str(discord_user_id))
        valid_count = int(stats["valid_message_count"])
        level = self._level_for_count(valid_count)
        batch_size = self._message_reward_interval(level)
        next_level = min(level + 1, self._settings.message_reward_max_level)
        level_floor = self._count_required_for_level(level)
        next_level_at = self._count_required_for_level(next_level)
        level_size = max(next_level_at - level_floor, 1)
        level_progress = min(max(valid_count - level_floor, 0), level_size)
        is_max_level = level >= self._settings.message_reward_max_level
        return {
            "valid_message_count": valid_count,
            "level": level,
            "next_level": next_level,
            "reward_amount": self._reward_amount(level),
            "messages_until_reward": self._messages_until_reward(valid_count),
            "batch_size": batch_size,
            "level_size": level_size,
            "level_progress": level_progress,
            "messages_until_level": 0 if is_max_level else max(next_level_at - valid_count, 0),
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
            new_count = int(stats["valid_message_count"]) + amount
            new_level = self._level_for_count(new_count)
            rewarded_batches = self._total_message_payouts_earned(new_count)
            await self._db.execute(
                """
                UPDATE message_reward_stats
                SET valid_message_count = %s,
                    level = %s,
                    rewarded_batches = %s
                WHERE discord_user_id = %s
                """,
                (new_count, new_level, rewarded_batches, discord_user_id_str),
            )
            await self._db.execute(
                """
                INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
                VALUES (%s, %s, %s, 'admin_chat_xp', %s)
                """,
                (discord_user_id_str, str(guild_id), str(channel_id), amount),
            )
            return await self.get_progress(discord_user_id)

    async def _record_message_locked(
        self,
        linked_account: dict[str, Any],
        guild_id: int,
        channel_id: int,
        content: str,
    ) -> dict[str, Any]:
        if not content.strip():
            return {"counted": False, "reason": "empty"}

        discord_user_id = str(linked_account["discord_user_id"])
        stats = await self._get_or_create_stats(discord_user_id)
        previous_count = int(stats["valid_message_count"])
        previous_batches = self._total_message_payouts_earned(previous_count)
        previous_level = int(stats["level"])
        new_count = previous_count + 1
        new_level = self._level_for_count(new_count)

        await self._db.execute(
            """
            UPDATE message_reward_stats
            SET valid_message_count = %s,
                level = %s,
                rewarded_batches = %s,
                last_valid_at = CURRENT_TIMESTAMP,
                last_message_fingerprint = NULL
            WHERE discord_user_id = %s
            """,
            (new_count, new_level, previous_batches, discord_user_id),
        )
        await self._db.execute(
            """
            INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
            VALUES (%s, %s, %s, 'message_valid', 1)
            """,
            (discord_user_id, str(guild_id), str(channel_id)),
        )

        target_batches = self._total_message_payouts_earned(new_count)
        due_batches = target_batches - previous_batches
        message_reward_amount = self._reward_amount(new_level) * max(due_batches, 0)
        leveled_up = new_level > previous_level
        level_bonus_amount = sum(
            self._level_bonus_amount(level)
            for level in range(previous_level + 1, new_level + 1)
        )
        amount = message_reward_amount + level_bonus_amount
        if amount <= 0:
            return {
                "counted": True,
                "rewarded": False,
                "level_up": False,
                "valid_message_count": new_count,
                "level": new_level,
                "messages_until_reward": self._messages_until_reward(new_count),
            }

        ledger_id = await self._create_pending_ledger(
            discord_user_id,
            int(linked_account["feather_user_id"]),
            amount,
            f"Message activity reward level {new_level}: {message_reward_amount} batch, {level_bonus_amount} level bonus",
        )
        try:
            response = await self._featherpanel.add_user_credits(int(linked_account["feather_user_id"]), amount)
        except Exception as exc:
            await self._mark_ledger_failed(ledger_id, str(exc))
            raise

        await self._mark_ledger_sent(ledger_id, response)
        await self._db.execute(
            """
            UPDATE message_reward_stats
            SET rewarded_batches = %s
            WHERE discord_user_id = %s
            """,
            (target_batches, discord_user_id),
        )
        return {
            "counted": True,
            "rewarded": True,
            "level_up": leveled_up,
            "amount": amount,
            "message_reward_amount": message_reward_amount,
            "level_bonus_amount": level_bonus_amount,
            "valid_message_count": new_count,
            "previous_level": previous_level,
            "level": new_level,
            "messages_until_reward": self._messages_until_reward(new_count),
        }

    async def _get_or_create_stats(self, discord_user_id: str) -> dict[str, Any]:
        stats = await self._db.fetch_one(
            "SELECT * FROM message_reward_stats WHERE discord_user_id = %s",
            (discord_user_id,),
        )
        if stats:
            return stats
        await self._db.execute(
            "INSERT INTO message_reward_stats (discord_user_id) VALUES (%s)",
            (discord_user_id,),
        )
        created = await self._db.fetch_one(
            "SELECT * FROM message_reward_stats WHERE discord_user_id = %s",
            (discord_user_id,),
        )
        if created is None:
            raise RuntimeError("Could not create message reward stats")
        return created

    def _level_for_count(self, valid_message_count: int) -> int:
        level = 0
        while (
            level < self._settings.message_reward_max_level
            and valid_message_count >= self._count_required_for_level(level + 1)
        ):
            level += 1
        return level

    def _count_required_for_level(self, level: int) -> int:
        early_thresholds = [0, 60, 160, 320, 550]
        if level < len(early_thresholds):
            return early_thresholds[level]
        extra_level = level - (len(early_thresholds) - 1)
        return early_thresholds[-1] + extra_level * max(self._settings.message_level_size, 250)

    def _reward_amount(self, level: int) -> int:
        amount = self._settings.message_reward_base_coins + (
            min(level, self._settings.message_reward_max_level)
            * self._settings.message_reward_coins_per_level
        )
        return min(
            max(amount, self._settings.message_reward_base_coins),
            max(
                self._settings.message_reward_max_coins,
                self._settings.message_reward_base_coins,
            ),
        )

    def _level_bonus_amount(self, reached_level: int) -> int:
        return min(100, 20 + max(reached_level - 1, 0) * 10)

    def _messages_until_reward(self, valid_message_count: int) -> int:
        interval = self._message_reward_interval(self._level_for_count(valid_message_count))
        level_floor = self._count_required_for_level(self._level_for_count(valid_message_count))
        progress_in_level = valid_message_count - level_floor
        remainder = progress_in_level % interval
        if remainder == 0:
            return interval
        return interval - remainder

    def _message_reward_interval(self, level: int) -> int:
        return min(90, 30 + min(level, self._settings.message_reward_max_level) * 5)

    def _total_message_payouts_earned(self, valid_message_count: int) -> int:
        payouts = 0
        for level in range(0, self._settings.message_reward_max_level + 1):
            level_start = self._count_required_for_level(level)
            next_start = self._count_required_for_level(level + 1)
            if valid_message_count <= level_start:
                break
            messages_in_level = min(valid_message_count, next_start) - level_start
            payouts += messages_in_level // self._message_reward_interval(level)
        return payouts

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
            VALUES (%s, %s, 'text_activity', %s, %s)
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
