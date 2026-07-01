from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from src.utils.timezones import normalize_timezone


def _required(name: str) -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value.strip()


def _optional(name: str, default: str = "") -> str:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def _optional_int(name: str, default: int) -> int:
    raw = _optional(name, str(default))
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable {name} must be an integer") from exc


def _optional_csv(name: str) -> tuple[str, ...]:
    raw = _optional(name)
    if not raw:
        return ()
    return tuple(part.strip() for part in raw.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    discord_token: str
    discord_client_id: str
    discord_guild_id: str | None

    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str

    featherpanel_base_url: str
    featherpanel_api_key: str
    featherpanel_api_secret: str
    featherpanel_auth_header: str
    featherpanel_auth_prefix: str

    bot_public_url: str
    callback_host: str
    callback_port: int
    timezone: str
    daily_base_credits: int
    daily_max_streak_bonus: int
    link_bypass_discord_ids: tuple[str, ...]
    activity_bypass_discord_ids: tuple[str, ...]
    message_reward_channel_ids: tuple[str, ...]
    message_reward_batch_size: int
    message_level_size: int
    message_reward_base_coins: int
    message_reward_coins_per_level: int
    message_reward_max_coins: int
    message_reward_max_level: int
    message_reward_cooldown_seconds: int
    message_reward_min_chars: int
    voice_reward_channel_ids: tuple[str, ...]
    voice_reward_batch_minutes: int
    voice_level_size_minutes: int
    voice_reward_base_coins: int
    voice_reward_coins_per_level: int
    voice_reward_max_level: int
    qotd_channel_id: str | None
    qotd_reward_amount: int
    qotd_window_hours: int
    shiritori_channel_id: str | None
    shiritori_turn_seconds: int
    shiritori_words_per_reward: int
    shiritori_batch_reward: int
    shiritori_winner_reward: int
    shiritori_daily_cap: int
    shiritori_min_players: int
    shiritori_wiktionary_enabled: bool
    shiritori_dictionary_timeout_seconds: int
    giveaway_bypass_role_ids: tuple[str, ...]
    boost_reward_amount: int
    boost_reward_channel_id: str | None


def load_settings() -> Settings:
    _load_env_file(Path(".env"))

    return Settings(
        discord_token=_required("DISCORD_TOKEN"),
        discord_client_id=_required("DISCORD_CLIENT_ID"),
        discord_guild_id=_optional("DISCORD_GUILD_ID") or None,
        db_host=_required("DB_HOST"),
        db_port=_optional_int("DB_PORT", 3306),
        db_name=_required("DB_NAME"),
        db_user=_required("DB_USER"),
        db_password=_required("DB_PASSWORD"),
        featherpanel_base_url=_required("FEATHERPANEL_BASE_URL").rstrip("/"),
        featherpanel_api_key=_optional("FEATHERPANEL_API_KEY"),
        featherpanel_api_secret=_optional("FEATHERPANEL_API_SECRET"),
        featherpanel_auth_header=_optional("FEATHERPANEL_AUTH_HEADER", "Authorization"),
        featherpanel_auth_prefix=_optional("FEATHERPANEL_AUTH_PREFIX", "Bearer"),
        bot_public_url=_optional("BOT_PUBLIC_URL", "http://localhost:8080").rstrip("/"),
        callback_host=_optional("CALLBACK_HOST", "0.0.0.0"),
        callback_port=_optional_int(
            "CALLBACK_PORT",
            _port_from_url(_optional("BOT_PUBLIC_URL", "http://localhost:8080")),
        ),
        timezone=normalize_timezone(_optional("TIMEZONE", "America/Montevideo")),
        daily_base_credits=_optional_int("DAILY_BASE_CREDITS", 5),
        daily_max_streak_bonus=_optional_int("DAILY_MAX_STREAK_BONUS", 20),
        link_bypass_discord_ids=_optional_csv("LINK_BYPASS_DISCORD_IDS"),
        activity_bypass_discord_ids=_optional_csv("ACTIVITY_BYPASS_DISCORD_IDS")
        or _optional_csv("LINK_BYPASS_DISCORD_IDS"),
        message_reward_channel_ids=_optional_csv("MESSAGE_REWARD_CHANNEL_IDS")
        or ("1457526198144995371",),
        message_reward_batch_size=_optional_int("MESSAGE_REWARD_BATCH_SIZE", 30),
        message_level_size=_optional_int("MESSAGE_LEVEL_SIZE", 150),
        message_reward_base_coins=max(_optional_int("MESSAGE_REWARD_BASE_COINS", 15), 1),
        message_reward_coins_per_level=max(
            _optional_int("MESSAGE_REWARD_COINS_PER_LEVEL", 2),
            0,
        ),
        message_reward_max_coins=max(
            _optional_int("MESSAGE_REWARD_MAX_COINS", 50),
            1,
        ),
        message_reward_max_level=_optional_int("MESSAGE_REWARD_MAX_LEVEL", 20),
        message_reward_cooldown_seconds=_optional_int("MESSAGE_REWARD_COOLDOWN_SECONDS", 45),
        message_reward_min_chars=_optional_int("MESSAGE_REWARD_MIN_CHARS", 8),
        voice_reward_channel_ids=_optional_csv("VOICE_REWARD_CHANNEL_IDS")
        or (
            "1457526184534478969",
            "1457526189794263134",
            "1457526191790620784",
            "1457526196526125070",
            "1457526204964929587",
            "1457526207607210248",
        ),
        voice_reward_batch_minutes=_optional_int("VOICE_REWARD_BATCH_MINUTES", 30),
        voice_level_size_minutes=_optional_int("VOICE_LEVEL_SIZE_MINUTES", 300),
        voice_reward_base_coins=_optional_int("VOICE_REWARD_BASE_COINS", 10),
        voice_reward_coins_per_level=_optional_int("VOICE_REWARD_COINS_PER_LEVEL", 5),
        voice_reward_max_level=_optional_int("VOICE_REWARD_MAX_LEVEL", 20),
        qotd_channel_id=_optional("QOTD_CHANNEL_ID", "1497039076677914724") or None,
        qotd_reward_amount=_optional_int("QOTD_REWARD_AMOUNT", 100),
        qotd_window_hours=_optional_int("QOTD_WINDOW_HOURS", 12),
        shiritori_channel_id=_optional("SHIRITORI_CHANNEL_ID") or None,
        shiritori_turn_seconds=_optional_int("SHIRITORI_TURN_SECONDS", 45),
        shiritori_words_per_reward=_optional_int("SHIRITORI_WORDS_PER_REWARD", 10),
        shiritori_batch_reward=_optional_int("SHIRITORI_BATCH_REWARD", 5),
        shiritori_winner_reward=_optional_int("SHIRITORI_WINNER_REWARD", 15),
        shiritori_daily_cap=_optional_int("SHIRITORI_DAILY_CAP", 30),
        shiritori_min_players=_optional_int("SHIRITORI_MIN_PLAYERS", 3),
        shiritori_wiktionary_enabled=_optional(
            "SHIRITORI_WIKTIONARY_ENABLED",
            "true",
        ).lower()
        in {"1", "true", "yes", "on"},
        shiritori_dictionary_timeout_seconds=max(
            _optional_int("SHIRITORI_DICTIONARY_TIMEOUT_SECONDS", 5),
            1,
        ),
        giveaway_bypass_role_ids=_optional_csv("GIVEAWAY_BYPASS_ROLE_IDS"),
        boost_reward_amount=max(_optional_int("BOOST_REWARD_AMOUNT", 1500), 1),
        boost_reward_channel_id=_optional("BOOST_REWARD_CHANNEL_ID") or None,
    )


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip().lstrip("\ufeff")
        if not key.replace("_", "").isalnum() or key[0].isdigit():
            continue

        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _port_from_url(url: str) -> int:
    parsed = urlparse(url)
    if parsed.port:
        return parsed.port
    if parsed.scheme == "https":
        return 443
    return 8080
