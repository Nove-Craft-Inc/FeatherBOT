from __future__ import annotations

import json
from asyncio import Lock
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class RewardService:
    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._daily_locks: dict[str, Lock] = {}

    async def claim_daily(self, linked_account: dict) -> dict:
        lock = self._daily_locks.setdefault(linked_account["discord_user_id"], Lock())
        async with lock:
            return await self._claim_daily_locked(linked_account)

    async def _claim_daily_locked(self, linked_account: dict) -> dict:
        today = self._today()
        current = await self._db.fetch_one(
            "SELECT * FROM daily_rewards WHERE discord_user_id = %s",
            (linked_account["discord_user_id"],),
        )

        if current and current["last_claimed_date"] == today:
            return {
                "claimed": False,
                "reason": "already_claimed",
                "streak": current["streak"],
                "retry_after": self._time_until_next_daily(),
            }

        streak = 1
        if current and current["last_claimed_date"] == today - timedelta(days=1):
            streak = int(current["streak"]) + 1

        amount = self._daily_amount(streak)
        ledger_id = await self._create_pending_ledger(
            linked_account["discord_user_id"],
            int(linked_account["feather_user_id"]),
            "daily",
            amount,
            f"Daily streak {streak}",
        )

        response = await self._featherpanel.add_user_credits(int(linked_account["feather_user_id"]), amount)
        await self._mark_ledger_sent(ledger_id, response)
        await self._save_daily_claim(linked_account["discord_user_id"], today, streak)

        return {"claimed": True, "amount": amount, "streak": streak}

    def _today(self) -> date:
        return datetime.now(ZoneInfo(self._settings.timezone)).date()

    def _time_until_next_daily(self) -> str:
        now = datetime.now(ZoneInfo(self._settings.timezone))
        next_claim = datetime.combine(now.date() + timedelta(days=1), time.min, tzinfo=ZoneInfo(self._settings.timezone))
        total_seconds = max(int((next_claim - now).total_seconds()), 0)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, _seconds = divmod(remainder, 60)
        return f"{hours}h {minutes}m"

    def _daily_amount(self, streak: int) -> int:
        streak_bonus = min(max(streak - 1, 0) * 2, self._settings.daily_max_streak_bonus)
        weekly_bonus = 10 if streak > 0 and streak % 7 == 0 else 0
        return self._settings.daily_base_credits + streak_bonus + weekly_bonus

    async def _create_pending_ledger(
        self,
        discord_user_id: str,
        feather_user_id: int,
        source: str,
        amount: int,
        reason: str,
    ) -> int:
        return await self._db.insert(
            """
            INSERT INTO credit_ledger (discord_user_id, feather_user_id, source, amount, reason)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (discord_user_id, feather_user_id, source, amount, reason),
        )

    async def _mark_ledger_sent(self, ledger_id: int, response: dict) -> None:
        await self._db.execute(
            """
            UPDATE credit_ledger
            SET status = 'sent', feather_response = %s, sent_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (json.dumps(response, ensure_ascii=True), ledger_id),
        )

    async def _save_daily_claim(self, discord_user_id: str, claimed_date: date, streak: int) -> None:
        await self._db.execute(
            """
            INSERT INTO daily_rewards (discord_user_id, last_claimed_date, streak, total_claims)
            VALUES (%s, %s, %s, 1)
            ON DUPLICATE KEY UPDATE
              last_claimed_date = VALUES(last_claimed_date),
              streak = VALUES(streak),
              total_claims = total_claims + 1
            """,
            (discord_user_id, claimed_date, streak),
        )
