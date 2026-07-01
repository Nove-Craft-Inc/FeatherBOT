from __future__ import annotations

import json
import random
import re
import unicodedata
from asyncio import Lock
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from src.config.settings import Settings
from src.db.database import Database
from src.services.featherpanel import FeatherPanelClient

try:
    from spellchecker import SpellChecker
except ImportError:
    SpellChecker = None


class ShiritoriService:
    STARTER_WORDS = (
        "casa",
        "estrella",
        "gato",
        "isla",
        "libro",
        "mesa",
        "nube",
        "planta",
        "queso",
        "raton",
        "silla",
        "tomate",
        "ventana",
        "zapato",
    )
    FALLBACK_WORDS = frozenset(
        {
            "agua", "aire", "arbol", "arena", "avion", "barco", "bosque", "botella",
            "cafe", "calle", "camino", "casa", "cielo", "ciudad", "comida", "corazon",
            "dado", "dedo", "dia", "dinero", "estrella", "familia", "flor", "fuego",
            "gato", "gente", "hoja", "hombre", "hotel", "idea", "iglesia", "isla",
            "jardin", "juego", "lapiz", "libro", "luna", "mano", "mar", "mesa",
            "mundo", "noche", "nombre", "nube", "ojo", "pan", "papel", "parque",
            "pato", "perro", "piedra", "planta", "playa", "puerta", "queso", "radio",
            "raton", "reloj", "rio", "ropa", "silla", "sol", "taza", "tiempo",
            "tomate", "tren", "universo", "uva", "vaca", "ventana", "vida", "zapato",
        }
    )

    def __init__(self, settings: Settings, db: Database, featherpanel: FeatherPanelClient) -> None:
        self._settings = settings
        self._db = db
        self._featherpanel = featherpanel
        self._locks: dict[str, Lock] = {}
        self._reward_locks: dict[str, Lock] = {}
        self._dictionary_locks: dict[str, Lock] = {}
        self._http_session: aiohttp.ClientSession | None = None
        self._spellchecker = SpellChecker(language="es", case_sensitive=False) if SpellChecker else None
        self._normalized_dictionary = (
            {
                self.normalize_word(word)
                for word in self._spellchecker.word_frequency.dictionary
                if len(word) >= 3
            }
            if self._spellchecker is not None
            else set()
        )

    async def connect(self) -> None:
        if not self._settings.shiritori_wiktionary_enabled:
            return
        timeout = aiohttp.ClientTimeout(
            total=self._settings.shiritori_dictionary_timeout_seconds
        )
        self._http_session = aiohttp.ClientSession(
            timeout=timeout,
            headers={
                "User-Agent": (
                    "VoryxRewards/1.0 "
                    "(https://voryxhost.com; support@voryxhost.com)"
                )
            },
        )

    async def close(self) -> None:
        if self._http_session is not None:
            await self._http_session.close()
            self._http_session = None

    async def active_game_for_parent(self, guild_id: int, parent_channel_id: int) -> dict[str, Any] | None:
        return await self._db.fetch_one(
            """
            SELECT * FROM shiritori_games
            WHERE guild_id = %s AND parent_channel_id = %s AND status = 'active'
            ORDER BY id DESC
            LIMIT 1
            """,
            (str(guild_id), str(parent_channel_id)),
        )

    async def create_game(
        self,
        guild_id: int,
        parent_channel_id: int,
        thread_id: int,
        started_by: int,
        initial_word: str | None = None,
    ) -> dict[str, Any]:
        word = initial_word or random.choice(self.STARTER_WORDS)
        normalized = self.normalize_word(word)
        if len(normalized) < 3 or not re.fullmatch("[a-z\\u00f1]+", normalized):
            raise ValueError("invalid_initial_word")

        game_id = await self._db.insert(
            """
            INSERT INTO shiritori_games (
              guild_id, parent_channel_id, thread_id, started_by,
              initial_word, current_word, required_letter
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(guild_id),
                str(parent_channel_id),
                str(thread_id),
                str(started_by),
                word.lower(),
                normalized,
                normalized[-1],
            ),
        )
        game = await self._db.fetch_one("SELECT * FROM shiritori_games WHERE id = %s", (game_id,))
        if game is None:
            raise RuntimeError("Could not create Shiritori game")
        return game

    async def process_word(
        self,
        thread_id: int,
        discord_user_id: int,
        linked_account: dict[str, Any],
        raw_word: str,
    ) -> dict[str, Any]:
        key = str(thread_id)
        lock = self._locks.setdefault(key, Lock())
        async with lock:
            return await self._process_word_locked(key, discord_user_id, linked_account, raw_word)

    async def _process_word_locked(
        self,
        thread_id: str,
        discord_user_id: int,
        linked_account: dict[str, Any],
        raw_word: str,
    ) -> dict[str, Any]:
        game = await self._db.fetch_one(
            "SELECT * FROM shiritori_games WHERE thread_id = %s",
            (thread_id,),
        )
        if not game or game["status"] != "active":
            return {"accepted": False, "reason": "not_active"}

        if self._is_expired(game):
            return {"accepted": False, "reason": "expired"}

        original = raw_word.strip().lower()
        normalized = self.normalize_word(original)
        if not re.fullmatch("[a-z\\u00f1]+", normalized):
            return {"accepted": False, "reason": "single_word"}
        if len(normalized) < 3:
            return {"accepted": False, "reason": "too_short"}
        if str(game.get("last_user_id") or "") == str(discord_user_id):
            return {"accepted": False, "reason": "same_player"}
        if normalized[0] != str(game["required_letter"]):
            return {
                "accepted": False,
                "reason": "wrong_letter",
                "required_letter": game["required_letter"],
            }

        dictionary_status = await self._dictionary_status(normalized)
        if dictionary_status == "blocked":
            return {"accepted": False, "reason": "blocked"}
        if dictionary_status != "accepted":
            validation = await self._validate_dictionary_word(original, normalized)
            if validation == "unavailable":
                return {"accepted": False, "reason": "dictionary_unavailable"}
            if validation != "accepted":
                return {"accepted": False, "reason": "unknown_word"}

        existing = await self._db.fetch_one(
            "SELECT id FROM shiritori_words WHERE game_id = %s AND normalized_word = %s",
            (game["id"], normalized),
        )
        if existing:
            return {"accepted": False, "reason": "repeated"}

        await self._db.execute(
            """
            INSERT INTO shiritori_words (game_id, discord_user_id, original_word, normalized_word)
            VALUES (%s, %s, %s, %s)
            """,
            (game["id"], str(discord_user_id), original, normalized),
        )
        await self._db.execute(
            """
            UPDATE shiritori_games
            SET current_word = %s,
                required_letter = %s,
                last_user_id = %s,
                winner_user_id = %s,
                word_count = word_count + 1,
                last_play_at = CURRENT_TIMESTAMP
            WHERE id = %s AND status = 'active'
            """,
            (normalized, normalized[-1], str(discord_user_id), str(discord_user_id), game["id"]),
        )
        await self._db.execute(
            """
            INSERT INTO shiritori_stats (discord_user_id, valid_words)
            VALUES (%s, 1)
            ON DUPLICATE KEY UPDATE valid_words = valid_words + 1
            """,
            (str(discord_user_id),),
        )
        await self._db.execute(
            """
            INSERT INTO activity_events (discord_user_id, guild_id, channel_id, event_type, points)
            VALUES (%s, %s, %s, 'shiritori_word', 1)
            """,
            (
                str(discord_user_id),
                str(game["guild_id"]),
                thread_id,
            ),
        )
        return {
            "accepted": True,
            "word": original,
            "required_letter": normalized[-1],
            "word_count": int(game["word_count"]) + 1,
            "feather_user_id": int(linked_account["feather_user_id"]),
        }

    async def finish_game(self, thread_id: int | str, reason: str) -> dict[str, Any]:
        key = str(thread_id)
        lock = self._locks.setdefault(key, Lock())
        async with lock:
            game = await self._db.fetch_one(
                "SELECT * FROM shiritori_games WHERE thread_id = %s",
                (key,),
            )
            if not game:
                return {"finished": False, "reason": "not_found"}
            if game["status"] != "active":
                return {"finished": False, "reason": "already_finished", "game": game}

            await self._db.execute(
                """
                UPDATE shiritori_games
                SET status = 'ended', end_reason = %s, ended_at = CURRENT_TIMESTAMP
                WHERE id = %s AND status = 'active'
                """,
                (reason, game["id"]),
            )
            game["status"] = "ended"
            game["end_reason"] = reason
            game["ended_at"] = datetime.utcnow()
            participants = await self._db.fetch_all(
                """
                SELECT
                  shiritori_words.discord_user_id,
                  COUNT(*) AS valid_words,
                  linked_accounts.feather_user_id,
                  linked_accounts.discord_username
                FROM shiritori_words
                JOIN linked_accounts
                  ON linked_accounts.discord_user_id = shiritori_words.discord_user_id
                WHERE shiritori_words.game_id = %s
                GROUP BY
                  shiritori_words.discord_user_id,
                  linked_accounts.feather_user_id,
                  linked_accounts.discord_username
                """,
                (game["id"],),
            )
            for participant in participants:
                await self._db.execute(
                    """
                    INSERT INTO shiritori_stats (discord_user_id, games_played)
                    VALUES (%s, 1)
                    ON DUPLICATE KEY UPDATE games_played = games_played + 1
                    """,
                    (participant["discord_user_id"],),
                )

            winner_id = str(game.get("winner_user_id") or "")
            if winner_id:
                await self._db.execute(
                    """
                    INSERT INTO shiritori_stats (discord_user_id, wins)
                    VALUES (%s, 1)
                    ON DUPLICATE KEY UPDATE wins = wins + 1
                    """,
                    (winner_id,),
                )

            rewards: list[dict[str, Any]] = []
            if len(participants) >= self._settings.shiritori_min_players:
                for participant in participants:
                    amount = (
                        int(participant["valid_words"])
                        // max(self._settings.shiritori_words_per_reward, 1)
                    ) * self._settings.shiritori_batch_reward
                    if str(participant["discord_user_id"]) == winner_id:
                        amount += self._settings.shiritori_winner_reward
                    paid = await self._pay_game_reward(game, participant, amount)
                    if paid:
                        rewards.append(paid)

            return {
                "finished": True,
                "game": game,
                "participants": participants,
                "participant_count": len(participants),
                "winner_user_id": winner_id or None,
                "rewards": rewards,
                "rewards_enabled": len(participants) >= self._settings.shiritori_min_players,
            }

    async def get_game(self, thread_id: int | str) -> dict[str, Any] | None:
        return await self._db.fetch_one(
            "SELECT * FROM shiritori_games WHERE thread_id = %s",
            (str(thread_id),),
        )

    async def get_expired_games(self) -> list[dict[str, Any]]:
        cutoff = datetime.utcnow() - timedelta(seconds=self._settings.shiritori_turn_seconds)
        return await self._db.fetch_all(
            """
            SELECT * FROM shiritori_games
            WHERE status = 'active' AND last_play_at <= %s
            """,
            (cutoff,),
        )

    async def get_ranking(self, guild_id: int, limit: int = 10) -> list[dict[str, Any]]:
        return await self._db.fetch_all(
            """
            SELECT
              shiritori_stats.discord_user_id,
              linked_accounts.discord_username,
              shiritori_stats.valid_words,
              shiritori_stats.games_played,
              shiritori_stats.wins,
              shiritori_stats.coins_earned
            FROM shiritori_stats
            JOIN linked_accounts
              ON linked_accounts.discord_user_id = shiritori_stats.discord_user_id
            WHERE EXISTS (
              SELECT 1
              FROM shiritori_words
              JOIN shiritori_games ON shiritori_games.id = shiritori_words.game_id
              WHERE shiritori_words.discord_user_id = shiritori_stats.discord_user_id
                AND shiritori_games.guild_id = %s
            )
            ORDER BY shiritori_stats.wins DESC, shiritori_stats.valid_words DESC
            LIMIT %s
            """,
            (str(guild_id), limit),
        )

    async def set_dictionary_word(self, word: str, status: str, added_by: int) -> str:
        original = word.strip().lower()
        normalized = self.normalize_word(original)
        if (
            len(normalized) < 3
            or status not in {"accepted", "blocked"}
            or not re.fullmatch("[a-z\\u00f1]+", normalized)
        ):
            raise ValueError("invalid_dictionary_word")
        await self._db.execute(
            """
            INSERT INTO shiritori_dictionary (normalized_word, display_word, status, added_by)
            VALUES (%s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              display_word = VALUES(display_word),
              status = VALUES(status),
              added_by = VALUES(added_by)
            """,
            (normalized, original, status, str(added_by)),
        )
        return normalized

    async def _pay_game_reward(
        self,
        game: dict[str, Any],
        participant: dict[str, Any],
        requested_amount: int,
    ) -> dict[str, Any] | None:
        discord_user_id = str(participant["discord_user_id"])
        lock = self._reward_locks.setdefault(discord_user_id, Lock())
        async with lock:
            return await self._pay_game_reward_locked(game, participant, requested_amount)

    async def _pay_game_reward_locked(
        self,
        game: dict[str, Any],
        participant: dict[str, Any],
        requested_amount: int,
    ) -> dict[str, Any] | None:
        if requested_amount <= 0:
            return None

        discord_user_id = str(participant["discord_user_id"])
        reward_date = datetime.now(ZoneInfo(self._settings.timezone)).date()
        daily = await self._db.fetch_one(
            """
            SELECT amount FROM shiritori_daily_rewards
            WHERE discord_user_id = %s AND reward_date = %s
            """,
            (discord_user_id, reward_date),
        )
        already_paid = int(daily["amount"]) if daily else 0
        amount = min(requested_amount, max(self._settings.shiritori_daily_cap - already_paid, 0))
        if amount <= 0:
            return None

        inserted = await self._db.execute(
            """
            INSERT IGNORE INTO shiritori_game_rewards (game_id, discord_user_id, amount)
            VALUES (%s, %s, %s)
            """,
            (game["id"], discord_user_id, amount),
        )
        if not inserted:
            return None

        feather_user_id = int(participant["feather_user_id"])
        ledger_id = await self._db.insert(
            """
            INSERT INTO credit_ledger (discord_user_id, feather_user_id, source, amount, reason)
            VALUES (%s, %s, 'shiritori', %s, %s)
            """,
            (discord_user_id, feather_user_id, amount, f"Shiritori game {game['id']} reward"),
        )
        try:
            response = await self._featherpanel.add_user_credits(feather_user_id, amount)
        except Exception as exc:
            await self._db.execute(
                """
                UPDATE credit_ledger
                SET status = 'failed', feather_response = %s
                WHERE id = %s
                """,
                (json.dumps({"error": str(exc)[:500]}, ensure_ascii=True), ledger_id),
            )
            await self._db.execute(
                """
                UPDATE shiritori_game_rewards
                SET ledger_id = %s, status = 'failed'
                WHERE game_id = %s AND discord_user_id = %s
                """,
                (ledger_id, game["id"], discord_user_id),
            )
            return None

        await self._db.execute(
            """
            UPDATE credit_ledger
            SET status = 'sent', feather_response = %s, sent_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (json.dumps(response, ensure_ascii=True), ledger_id),
        )
        await self._db.execute(
            """
            UPDATE shiritori_game_rewards
            SET ledger_id = %s, status = 'sent', sent_at = CURRENT_TIMESTAMP
            WHERE game_id = %s AND discord_user_id = %s
            """,
            (ledger_id, game["id"], discord_user_id),
        )
        await self._db.execute(
            """
            INSERT INTO shiritori_daily_rewards (discord_user_id, reward_date, amount)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE amount = amount + VALUES(amount)
            """,
            (discord_user_id, reward_date, amount),
        )
        await self._db.execute(
            """
            UPDATE shiritori_stats
            SET coins_earned = coins_earned + %s
            WHERE discord_user_id = %s
            """,
            (amount, discord_user_id),
        )
        return {
            "discord_user_id": discord_user_id,
            "discord_username": participant["discord_username"],
            "amount": amount,
        }

    async def _dictionary_status(self, normalized: str) -> str | None:
        row = await self._db.fetch_one(
            "SELECT status FROM shiritori_dictionary WHERE normalized_word = %s",
            (normalized,),
        )
        return str(row["status"]) if row else None

    async def _validate_dictionary_word(
        self,
        original: str,
        normalized: str,
    ) -> str:
        if normalized in self._normalized_dictionary or normalized in self.FALLBACK_WORDS:
            return "accepted"

        cached = await self._db.fetch_one(
            """
            SELECT status FROM shiritori_word_cache
            WHERE normalized_word = %s
            """,
            (normalized,),
        )
        if cached:
            return str(cached["status"])

        if not self._settings.shiritori_wiktionary_enabled:
            return "rejected"

        lock = self._dictionary_locks.setdefault(normalized, Lock())
        async with lock:
            cached = await self._db.fetch_one(
                """
                SELECT status FROM shiritori_word_cache
                WHERE normalized_word = %s
                """,
                (normalized,),
            )
            if cached:
                return str(cached["status"])

            status = await self._lookup_wiktionary(original)
            if status == "unavailable":
                return status

            await self._db.execute(
                """
                INSERT INTO shiritori_word_cache (
                  normalized_word, display_word, status, source
                )
                VALUES (%s, %s, %s, 'es_wiktionary')
                ON DUPLICATE KEY UPDATE
                  display_word = VALUES(display_word),
                  status = VALUES(status),
                  source = VALUES(source),
                  checked_at = CURRENT_TIMESTAMP
                """,
                (normalized, original, status),
            )
            return status

    async def _lookup_wiktionary(self, word: str) -> str:
        if self._http_session is None:
            return "unavailable"

        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "redirects": "1",
            "titles": word,
        }
        try:
            async with self._http_session.get(
                "https://es.wiktionary.org/w/api.php",
                params=params,
            ) as response:
                if response.status != 200:
                    return "unavailable"
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError):
            return "unavailable"

        pages = payload.get("query", {}).get("pages", [])
        if not pages or not isinstance(pages[0], dict):
            return "unavailable"
        return "rejected" if "missing" in pages[0] else "accepted"

    def _is_expired(self, game: dict[str, Any]) -> bool:
        last_play_at = game["last_play_at"]
        return datetime.utcnow() - last_play_at > timedelta(seconds=self._settings.shiritori_turn_seconds)

    @staticmethod
    def normalize_word(word: str) -> str:
        protected = word.strip().lower().replace("\u00f1", "\uffff")
        decomposed = unicodedata.normalize("NFKD", protected)
        plain = "".join(char for char in decomposed if not unicodedata.combining(char))
        return plain.replace("\uffff", "\u00f1")
