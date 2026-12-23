"""Distributed login brute-force protection backed by atomic Redis Lua."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from pathlib import Path

from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.redis_client import RedisManager
from app.monitoring.metrics import LOGIN_THROTTLED_TOTAL, REDIS_ERRORS_TOTAL
from app.rate_limiter.key_builder import RateLimitKeyBuilder

logger = logging.getLogger(__name__)

LUA_LOGIN_PATH = Path(__file__).parent / "lua" / "login_attempts.lua"
LOGIN_SCRIPT_NAME = "login_attempts"


@dataclass(frozen=True, slots=True)
class LoginReservation:
    """Result of atomically reserving a login attempt slot before Argon2 verification."""

    allowed: bool
    retry_after: int
    scope: str  # ok | cooldown | account | ip
    server_now_ms: int


class LoginBruteForceLimiter:
    """Atomic account + IP login attempt limiting and temporary failure cooldowns."""

    def __init__(
        self,
        redis_manager: RedisManager,
        settings: Settings,
        key_builder: RateLimitKeyBuilder,
    ) -> None:
        self._redis = redis_manager
        self._settings = settings
        self._keys = key_builder
        self._instance_id = settings.instance_id
        self._redis.register_script_from_file(LOGIN_SCRIPT_NAME, LUA_LOGIN_PATH)

    async def reserve_attempt(self, *, email: str, client_ip: str) -> LoginReservation:
        """Atomically reserve an attempt slot before password hashing."""
        keys = [
            self._keys.login_account_key(email),
            self._keys.login_ip_key(client_ip),
            self._keys.login_failure_key(email),
            self._keys.login_cooldown_key(email),
        ]
        nonce = uuid.uuid4().hex[:12]
        args: list[str | int] = [
            "reserve",
            self._settings.login_account_max_attempts,
            self._settings.login_ip_max_attempts,
            self._settings.login_window_seconds,
            nonce,
        ]
        try:
            raw = await self._redis.eval_script(LOGIN_SCRIPT_NAME, keys, args)
        except RedisError:
            REDIS_ERRORS_TOTAL.labels(
                operation="login_reserve",
                failure_action="fail_closed",
                instance_id=self._instance_id,
            ).inc()
            logger.error("Redis unavailable during login attempt reservation")
            raise

        allowed = int(raw[0]) == 1
        retry_after = int(raw[1])
        scope = str(raw[2])
        server_now_ms = int(raw[3])

        if not allowed:
            LOGIN_THROTTLED_TOTAL.labels(scope=scope, instance_id=self._instance_id).inc()

        return LoginReservation(
            allowed=allowed,
            retry_after=retry_after,
            scope=scope,
            server_now_ms=server_now_ms,
        )

    async def record_failure(self, *, email: str) -> tuple[int, bool]:
        """Record a failed login attempt and activate cooldown when threshold is reached."""
        keys = [
            self._keys.login_failure_key(email),
            self._keys.login_cooldown_key(email),
        ]
        nonce = uuid.uuid4().hex[:12]
        args: list[str | int] = [
            "record_failure",
            self._settings.login_max_failed_attempts,
            self._settings.login_window_seconds,
            self._settings.login_cooldown_seconds,
            nonce,
        ]
        try:
            raw = await self._redis.eval_script(LOGIN_SCRIPT_NAME, keys, args)
        except RedisError:
            REDIS_ERRORS_TOTAL.labels(
                operation="login_record_failure",
                failure_action="logged",
                instance_id=self._instance_id,
            ).inc()
            logger.error("Redis error recording failed login attempt")
            return (0, False)

        return int(raw[0]), int(raw[1]) == 1

    async def record_success(self, *, email: str, login_start_ms: int) -> None:
        """Clear failures/cooldown at or before login_start_ms without resetting IP limits."""
        keys = [
            self._keys.login_failure_key(email),
            self._keys.login_cooldown_key(email),
        ]
        args: list[str | int] = ["record_success", login_start_ms]
        try:
            await self._redis.eval_script(LOGIN_SCRIPT_NAME, keys, args)
        except RedisError:
            REDIS_ERRORS_TOTAL.labels(
                operation="login_record_success",
                failure_action="logged",
                instance_id=self._instance_id,
            ).inc()
            logger.error("Redis error clearing login failure state on success")
