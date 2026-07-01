from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones


def normalize_timezone(value: str, default: str = "UTC") -> str:
    candidate = (value or default).strip()
    if not candidate:
        candidate = default

    try:
        ZoneInfo(candidate)
        return candidate
    except ZoneInfoNotFoundError:
        pass

    lower_candidate = candidate.lower()
    for timezone in available_timezones():
        if timezone.lower() == lower_candidate:
            return timezone

    aliases = {
        "montevideo": "America/Montevideo",
        "uruguay": "America/Montevideo",
        "utc": "UTC",
        "gmt": "UTC",
    }
    alias = aliases.get(lower_candidate)
    if alias:
        ZoneInfo(alias)
        return alias

    ZoneInfo(default)
    return default

