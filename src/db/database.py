from __future__ import annotations

from pathlib import Path
from typing import Any

import aiomysql

from src.config.settings import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pool: aiomysql.Pool | None = None

    async def connect(self) -> None:
        self._pool = await aiomysql.create_pool(
            host=self._settings.db_host,
            port=self._settings.db_port,
            user=self._settings.db_user,
            password=self._settings.db_password,
            db=self._settings.db_name,
            autocommit=True,
            charset="utf8mb4",
            cursorclass=aiomysql.DictCursor,
        )

    async def close(self) -> None:
        if self._pool is None:
            return
        self._pool.close()
        await self._pool.wait_closed()
        self._pool = None

    async def execute(self, query: str, params: tuple[Any, ...] = ()) -> int:
        if self._pool is None:
            raise RuntimeError("Database pool is not connected")
        async with self._pool.acquire() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, params)
                return cursor.rowcount

    async def insert(self, query: str, params: tuple[Any, ...] = ()) -> int:
        if self._pool is None:
            raise RuntimeError("Database pool is not connected")
        async with self._pool.acquire() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, params)
                return int(cursor.lastrowid)

    async def fetch_one(self, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        if self._pool is None:
            raise RuntimeError("Database pool is not connected")
        async with self._pool.acquire() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, params)
                return await cursor.fetchone()

    async def fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        if self._pool is None:
            raise RuntimeError("Database pool is not connected")
        async with self._pool.acquire() as connection:
            async with connection.cursor() as cursor:
                await cursor.execute(query, params)
                rows = await cursor.fetchall()
                return list(rows)

    async def run_migration_file(self, path: Path) -> None:
        sql = path.read_text(encoding="utf-8")
        statements = [statement.strip() for statement in sql.split(";") if statement.strip()]
        for statement in statements:
            await self.execute(statement)
