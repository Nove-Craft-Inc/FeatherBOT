from __future__ import annotations

import asyncio

from src.bot import FeatherBot
from src.config.settings import load_settings


async def main() -> None:
    settings = load_settings()
    bot = FeatherBot(settings)
    async with bot:
        await bot.start(settings.discord_token)


if __name__ == "__main__":
    asyncio.run(main())

