"""Python wrapper for the atomic Redis Lua Token Bucket script."""

from __future__ import annotations

import logging
import time
from pathlib import Path

from redis.exceptions import RedisError

from app.core.redis_client import RedisManager
from app.monitoring.metrics import (
    RATE_LIMIT_DECISION_DURATION_SECONDS,
    RATE_LIMIT_DECISIONS_TOTAL,
    REDIS_ERRORS_TOTAL,
)
from app.rate_limiter.decision import BucketRule, RateLimitDecision

logger = logging.getLogger(__name__)

LUA_TOKEN_BUCKET_PATH = Path(__file__).parent / "lua" / "token_bucket.lua"
TOKEN_BUCKET_SCRIPT_NAME = "token_bucket"


class TokenBucketRateLimiter:
    """Evaluates multi-policy token bucket rules atomically in Redis."""

    def __init__(self, redis_manager: RedisManager, instance_id: str) -> None:
        self._redis = redis_manager
        self._instance_id = instance_id
        self._redis.register_script_from_file(TOKEN_BUCKET_SCRIPT_NAME, LUA_TOKEN_BUCKET_PATH)

    async def evaluate(self, rules: list[BucketRule], *, route_id: str) -> RateLimitDecision:
        """Atomically evaluate all rules; raises RedisError on connectivity/timeout failure."""
        if not rules:
            raise ValueError("At least one BucketRule is required.")

        keys = [rule.key for rule in rules]
        args: list[str | int | float] = [len(rules)]
        for rule in rules:
            args.extend([rule.capacity, rule.refill_rate, rule.cost, rule.min_ttl_seconds])

        start = time.perf_counter()
        try:
            raw = await self._redis.eval_script(TOKEN_BUCKET_SCRIPT_NAME, keys, args)
        except RedisError:
            REDIS_ERRORS_TOTAL.labels(
                operation="token_bucket",
                failure_action="handled_by_policy",
                instance_id=self._instance_id,
            ).inc()
            logger.error(
                "Redis error during token bucket evaluation",
                extra={"route": route_id},
            )
            raise
        finally:
            duration = time.perf_counter() - start
            RATE_LIMIT_DECISION_DURATION_SECONDS.labels(instance_id=self._instance_id).observe(
                duration
            )

        allowed = int(raw[0]) == 1
        retry_after = int(raw[1])
        binding_idx = max(0, min(len(rules) - 1, int(raw[2]) - 1))
        limit = int(raw[3])
        remaining = int(raw[4])
        reset_seconds = int(raw[5])

        binding_policy = rules[binding_idx].policy_name
        outcome = "allowed" if allowed else "rejected"
        RATE_LIMIT_DECISIONS_TOTAL.labels(
            outcome=outcome,
            policy=binding_policy,
            route=route_id,
            instance_id=self._instance_id,
        ).inc()

        return RateLimitDecision(
            allowed=allowed,
            retry_after=retry_after,
            binding_policy=binding_policy,
            limit=limit,
            remaining=remaining,
            reset_seconds=reset_seconds,
        )
