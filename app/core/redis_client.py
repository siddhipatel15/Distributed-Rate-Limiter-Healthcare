"""Asynchronous Redis client with bounded timeouts and Lua script caching."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import NoScriptError, RedisError

from app.core.config import Settings


class RedisManager:
    """Manages shared async Redis connection pool and EVALSHA script caching."""

    def __init__(self, settings: Settings) -> None:
        self._client: aioredis.Redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=settings.redis_connect_timeout_seconds,
            socket_timeout=settings.redis_command_timeout_seconds,
            retry_on_timeout=False,
            health_check_interval=30,
        )
        self._scripts: dict[str, tuple[str, str | None]] = {}

    @property
    def client(self) -> aioredis.Redis:
        return self._client

    def register_script_from_file(self, name: str, path: Path) -> None:
        """Load Lua script source from disk; SHA is loaded lazily on first execution."""
        source = path.read_text(encoding="utf-8")
        self._scripts[name] = (source, None)

    async def eval_script(
        self,
        name: str,
        keys: list[str],
        args: list[str | int | float],
    ) -> Any:
        """Execute a registered Lua script via EVALSHA with safe NOSCRIPT reload recovery."""
        source, sha = self._scripts[name]
        if sha is None:
            sha = await self._client.script_load(source)
            self._scripts[name] = (source, sha)

        try:
            return await self._client.evalsha(sha, len(keys), *keys, *args)
        except NoScriptError:
            sha = await self._client.script_load(source)
            self._scripts[name] = (source, sha)
            return await self._client.evalsha(sha, len(keys), *keys, *args)

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except RedisError:
            return False

    async def close(self) -> None:
        await self._client.aclose()
