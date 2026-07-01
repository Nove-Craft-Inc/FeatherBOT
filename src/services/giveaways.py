from __future__ import annotations

from asyncio import Lock
from datetime import datetime
import json
from secrets import SystemRandom
from typing import Any

from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient


class GiveawayService:
    def __init__(self, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[int, Lock] = {}
        self._random = SystemRandom()

    async def create(
        self,
        *,
        guild_id: int,
        channel_id: int,
        message_id: int,
        created_by: int,
        title: str,
        prize_amount: int,
        winner_count: int,
        ends_at: datetime,
        min_chat_level: int,
        min_voice_level: int,
        required_role_id: int | None,
    ) -> int:
        return await self._db.insert(
            """
            INSERT INTO giveaways (
              guild_id, channel_id, message_id, created_by, title, description,
              prize_amount, winner_count, min_chat_level, min_voice_level,
              required_role_id, ends_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(guild_id),
                str(channel_id),
                str(message_id),
                str(created_by),
                title,
                "",
                prize_amount,
                winner_count,
                min_chat_level,
                min_voice_level,
                str(required_role_id) if required_role_id else None,
                ends_at,
            ),
        )

    async def get_by_message(self, message_id: int) -> dict[str, Any] | None:
        return await self._db.fetch_one(
            "SELECT * FROM giveaways WHERE message_id = %s",
            (str(message_id),),
        )

    async def get(self, giveaway_id: int) -> dict[str, Any] | None:
        return await self._db.fetch_one(
            "SELECT * FROM giveaways WHERE id = %s",
            (giveaway_id,),
        )

    async def get_expired(self) -> list[dict[str, Any]]:
        return await self._db.fetch_all(
            """
            SELECT * FROM giveaways
            WHERE status = 'active' AND ends_at <= UTC_TIMESTAMP()
            ORDER BY ends_at
            """
        )

    async def enter(
        self,
        giveaway: dict[str, Any],
        discord_user_id: int,
        bypass: bool,
    ) -> dict[str, Any]:
        if giveaway["status"] != "active":
            return {"entered": False, "reason": "ended"}
        if giveaway["ends_at"] <= datetime.utcnow():
            return {"entered": False, "reason": "ended"}

        eligibility = await self.check_progress_requirements(giveaway, discord_user_id, bypass)
        if not eligibility["eligible"]:
            return {"entered": False, **eligibility}

        inserted = await self._db.execute(
            """
            INSERT IGNORE INTO giveaway_entries (giveaway_id, discord_user_id, bypass_used)
            VALUES (%s, %s, %s)
            """,
            (giveaway["id"], str(discord_user_id), int(bypass)),
        )
        count = await self.entry_count(int(giveaway["id"]))
        return {
            "entered": bool(inserted),
            "reason": "entered" if inserted else "already_entered",
            "entry_count": count,
        }

    async def check_progress_requirements(
        self,
        giveaway: dict[str, Any],
        discord_user_id: int,
        bypass: bool,
    ) -> dict[str, Any]:
        account = await self._db.fetch_one(
            "SELECT * FROM linked_accounts WHERE discord_user_id = %s",
            (str(discord_user_id),),
        )
        if not account:
            return {"eligible": False, "reason": "not_linked"}
        if bypass:
            return {"eligible": True, "account": account}

        progress = await self._db.fetch_one(
            """
            SELECT
              COALESCE(message_reward_stats.level, 0) AS chat_level,
              COALESCE(voice_reward_stats.level, 0) AS voice_level
            FROM linked_accounts
            LEFT JOIN message_reward_stats
              ON message_reward_stats.discord_user_id = linked_accounts.discord_user_id
            LEFT JOIN voice_reward_stats
              ON voice_reward_stats.discord_user_id = linked_accounts.discord_user_id
            WHERE linked_accounts.discord_user_id = %s
            """,
            (str(discord_user_id),),
        )
        chat_level = int(progress["chat_level"]) if progress else 0
        voice_level = int(progress["voice_level"]) if progress else 0
        if chat_level < int(giveaway["min_chat_level"]):
            return {
                "eligible": False,
                "reason": "chat_level",
                "required": int(giveaway["min_chat_level"]),
                "current": chat_level,
            }
        if voice_level < int(giveaway["min_voice_level"]):
            return {
                "eligible": False,
                "reason": "voice_level",
                "required": int(giveaway["min_voice_level"]),
                "current": voice_level,
            }
        return {"eligible": True, "account": account}

    async def entries(self, giveaway_id: int) -> list[dict[str, Any]]:
        return await self._db.fetch_all(
            """
            SELECT * FROM giveaway_entries
            WHERE giveaway_id = %s
            ORDER BY entered_at
            """,
            (giveaway_id,),
        )

    async def entry_count(self, giveaway_id: int) -> int:
        row = await self._db.fetch_one(
            "SELECT COUNT(*) AS total FROM giveaway_entries WHERE giveaway_id = %s",
            (giveaway_id,),
        )
        return int(row["total"]) if row else 0

    def choose_winners(
        self,
        eligible_entries: list[dict[str, Any]],
        winner_count: int,
    ) -> list[dict[str, Any]]:
        count = min(max(winner_count, 0), len(eligible_entries))
        return self._random.sample(eligible_entries, count) if count else []

    async def finish(
        self,
        giveaway: dict[str, Any],
        winners: list[dict[str, Any]],
    ) -> dict[str, Any]:
        giveaway_id = int(giveaway["id"])
        lock = self._locks.setdefault(giveaway_id, Lock())
        async with lock:
            current = await self.get(giveaway_id)
            if not current or current["status"] != "active":
                return {"finished": False, "reason": "already_finished"}
            if current.get("prize_type") not in {None, "voryxcoins"}:
                await self._db.execute(
                    """
                    UPDATE giveaways
                    SET status = 'ended', ended_at = UTC_TIMESTAMP()
                    WHERE id = %s
                    """,
                    (giveaway_id,),
                )
                return {
                    "finished": True,
                    "winners": [],
                    "reason": "unsupported_legacy_prize",
                }

            await self._db.execute(
                """
                UPDATE giveaways
                SET status = 'processing', ended_at = UTC_TIMESTAMP()
                WHERE id = %s AND status = 'active'
                """,
                (giveaway_id,),
            )

            pending: list[dict[str, Any]] = []
            for winner in winners:
                reward = await self._create_claim(current, winner)
                if reward:
                    pending.append(reward)

            await self._db.execute(
                """
                UPDATE giveaways
                SET status = 'ended', ended_at = UTC_TIMESTAMP()
                WHERE id = %s
                """,
                (giveaway_id,),
            )
            return {"finished": True, "winners": pending}

    async def _create_claim(
        self,
        giveaway: dict[str, Any],
        winner: dict[str, Any],
    ) -> dict[str, Any] | None:
        discord_user_id = str(winner["discord_user_id"])
        account = winner["account"]
        amount = int(giveaway["prize_amount"])
        inserted = await self._db.execute(
            """
            INSERT IGNORE INTO giveaway_rewards (
              giveaway_id, discord_user_id, feather_user_id, amount, status, claim_expires_at
            )
            VALUES (%s, %s, %s, %s, 'pending_claim', UTC_TIMESTAMP() + INTERVAL 4 HOUR)
            """,
            (giveaway["id"], discord_user_id, account["feather_user_id"], amount),
        )
        if not inserted:
            return None

        reward = await self._db.fetch_one(
            """
            SELECT giveaway_rewards.*, giveaways.title
            FROM giveaway_rewards
            JOIN giveaways ON giveaways.id = giveaway_rewards.giveaway_id
            WHERE giveaway_rewards.giveaway_id = %s
              AND giveaway_rewards.discord_user_id = %s
            """,
            (giveaway["id"], discord_user_id),
        )
        return dict(reward) if reward else None

    async def claim_pending_reward(self, discord_user_id: int) -> dict[str, Any]:
        reward = await self._db.fetch_one(
            """
            SELECT giveaway_rewards.*, giveaways.title
            FROM giveaway_rewards
            JOIN giveaways ON giveaways.id = giveaway_rewards.giveaway_id
            WHERE giveaway_rewards.discord_user_id = %s
              AND giveaway_rewards.status = 'pending_claim'
              AND giveaway_rewards.claim_expires_at > UTC_TIMESTAMP()
            ORDER BY giveaway_rewards.created_at
            LIMIT 1
            """,
            (str(discord_user_id),),
        )
        if not reward:
            return {"claimed": False, "reason": "not_found"}

        giveaway = {"id": reward["giveaway_id"], "title": reward["title"]}
        result = await self._pay_reward(giveaway, reward)
        return {"claimed": bool(result), "reward": result, "reason": "claimed" if result else "failed"}

    async def get_expired_claims(self) -> list[dict[str, Any]]:
        return await self._db.fetch_all(
            """
            SELECT giveaway_rewards.*, giveaways.guild_id, giveaways.channel_id,
                   giveaways.title, giveaways.prize_amount, giveaways.winner_count,
                   giveaways.min_chat_level, giveaways.min_voice_level,
                   giveaways.required_role_id
            FROM giveaway_rewards
            JOIN giveaways ON giveaways.id = giveaway_rewards.giveaway_id
            WHERE giveaway_rewards.status = 'pending_claim'
              AND giveaway_rewards.claim_expires_at <= UTC_TIMESTAMP()
            ORDER BY giveaway_rewards.claim_expires_at
            """
        )

    async def expire_claim(self, giveaway_id: int, discord_user_id: str) -> None:
        await self._db.execute(
            """
            UPDATE giveaway_rewards
            SET status = 'expired'
            WHERE giveaway_id = %s AND discord_user_id = %s AND status = 'pending_claim'
            """,
            (giveaway_id, discord_user_id),
        )

    async def previous_reward_user_ids(self, giveaway_id: int) -> set[str]:
        rows = await self._db.fetch_all(
            "SELECT discord_user_id FROM giveaway_rewards WHERE giveaway_id = %s",
            (giveaway_id,),
        )
        return {str(row["discord_user_id"]) for row in rows}

    async def create_reroll_claim(
        self,
        giveaway: dict[str, Any],
        winner: dict[str, Any],
    ) -> dict[str, Any] | None:
        return await self._create_claim(giveaway, winner)

    async def _pay_reward(
        self,
        giveaway: dict[str, Any],
        reward: dict[str, Any],
    ) -> dict[str, Any] | None:
        discord_user_id = str(reward["discord_user_id"])
        amount = int(reward["amount"])
        locked = await self._db.execute(
            """
            UPDATE giveaway_rewards
            SET status = 'processing'
            WHERE giveaway_id = %s
              AND discord_user_id = %s
              AND status = 'pending_claim'
              AND claim_expires_at > UTC_TIMESTAMP()
            """,
            (giveaway["id"], discord_user_id),
        )
        if not locked:
            return None

        ledger_id = await self._db.insert(
            """
            INSERT INTO credit_ledger (discord_user_id, feather_user_id, source, amount, reason)
            VALUES (%s, %s, 'giveaway', %s, %s)
            """,
            (
                discord_user_id,
                reward["feather_user_id"],
                amount,
                f"Giveaway {giveaway['id']}: {giveaway['title']}",
            ),
        )
        try:
            response = await self._featherpanel.add_user_credits(
                int(reward["feather_user_id"]),
                amount,
            )
        except Exception as exc:
            error = json.dumps({"error": str(exc)[:500]}, ensure_ascii=True)
            await self._db.execute(
                "UPDATE credit_ledger SET status = 'failed', feather_response = %s WHERE id = %s",
                (error, ledger_id),
            )
            await self._db.execute(
                """
                UPDATE giveaway_rewards
                SET ledger_id = %s, status = 'failed'
                WHERE giveaway_id = %s AND discord_user_id = %s
                """,
                (ledger_id, giveaway["id"], discord_user_id),
            )
            return None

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
            UPDATE giveaway_rewards
            SET ledger_id = %s, status = 'sent', claimed_at = UTC_TIMESTAMP(), sent_at = UTC_TIMESTAMP()
            WHERE giveaway_id = %s AND discord_user_id = %s
            """,
            (ledger_id, giveaway["id"], discord_user_id),
        )
        return {
            "discord_user_id": discord_user_id,
            "giveaway_id": int(giveaway["id"]),
            "title": giveaway["title"],
            "amount": amount,
        }
