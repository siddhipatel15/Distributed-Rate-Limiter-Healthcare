"""Token bucket Lua script tests executed against real Redis."""

from __future__ import annotations

import asyncio

import pytest
from app.core.config import Settings
from app.core.redis_client import RedisManager
from app.rate_limiter.decision import BucketRule
from app.rate_limiter.token_bucket import TokenBucketRateLimiter

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_token_bucket_capacity_refill_cost_and_noscript_recovery(clean_redis):
    kw = clean_redis.connection_pool.connection_kwargs
    redis_mgr = RedisManager(
        Settings(
            app_env="test",
            redis_url=f"redis://{kw['host']}:{kw['port']}/{kw['db']}",
            jwt_secret_key="test-jwt-secret-key-at-least-32-chars-long",
            hmac_key="test-hmac-secret-key-at-least-32-chars-long",
        )
    )
    limiter = TokenBucketRateLimiter(redis_mgr, instance_id="unit-test")
    try:
        rule = BucketRule(
            policy_name="user",
            key="healthcare:rl:v1:unit:bucket1",
            capacity=3.0,
            refill_rate=2.0,  # 2 tokens/sec
            cost=1.0,
        )
        # Initial capacity allows exactly 3
        d1 = await limiter.evaluate([rule], route_id="GET:/test")
        d2 = await limiter.evaluate([rule], route_id="GET:/test")
        d3 = await limiter.evaluate([rule], route_id="GET:/test")
        d4 = await limiter.evaluate([rule], route_id="GET:/test")
        assert (d1.allowed, d2.allowed, d3.allowed, d4.allowed) == (True, True, True, False)
        assert d4.retry_after >= 1

        # TTL must exceed full refill time (ceil(3/2 * 2) + 60 = 63s)
        ttl = await clean_redis.ttl(rule.key)
        assert ttl >= 60

        # Wait ~0.6s -> >=1 fractional token refilled
        await asyncio.sleep(0.6)
        d5 = await limiter.evaluate([rule], route_id="GET:/test")
        assert d5.allowed is True

        # Flush Redis script cache -> NOSCRIPT recovery reloads transparently
        await clean_redis.script_flush()
        d6 = await limiter.evaluate([rule], route_id="GET:/test")
        assert d6.binding_policy == "user"

        # Custom cost > available rejected without consuming remaining tokens
        heavy = BucketRule(
            policy_name="route",
            key="healthcare:rl:v1:unit:heavy",
            capacity=5.0,
            refill_rate=1.0,
            cost=3.0,
        )
        h1 = await limiter.evaluate([heavy], route_id="POST:/heavy")
        h2 = await limiter.evaluate([heavy], route_id="POST:/heavy")
        assert h1.allowed is True and h1.remaining == 2
        assert h2.allowed is False and h2.retry_after == 1

        # Malformed state resets cleanly to capacity
        await clean_redis.hset(
            "healthcare:rl:v1:unit:corrupt", mapping={"tokens": "NaN", "last_refill": "bad"}
        )
        corrupt = BucketRule(
            policy_name="ip",
            key="healthcare:rl:v1:unit:corrupt",
            capacity=2.0,
            refill_rate=0.5,
        )
        c1 = await limiter.evaluate([corrupt], route_id="GET:/corrupt")
        assert c1.allowed is True and c1.remaining == 1

        # Backward clock (future last_refill timestamp) handled conservatively (elapsed=0)
        await clean_redis.hset(
            "healthcare:rl:v1:unit:future",
            mapping={"tokens": "0.0", "last_refill": "9999999999.0"},
        )
        future_rule = BucketRule(
            policy_name="ip",
            key="healthcare:rl:v1:unit:future",
            capacity=5.0,
            refill_rate=10.0,
        )
        f1 = await limiter.evaluate([future_rule], route_id="GET:/future")
        assert f1.allowed is False
    finally:
        await redis_mgr.close()


@pytest.mark.asyncio
async def test_no_partial_token_consumption_when_one_policy_blocks(clean_redis):
    kw = clean_redis.connection_pool.connection_kwargs
    redis_mgr = RedisManager(
        Settings(
            app_env="test",
            redis_url=f"redis://{kw['host']}:{kw['port']}/{kw['db']}",
            jwt_secret_key="test-jwt-secret-key-at-least-32-chars-long",
            hmac_key="test-hmac-secret-key-at-least-32-chars-long",
        )
    )
    limiter = TokenBucketRateLimiter(redis_mgr, instance_id="unit-test")
    try:
        user_rule = BucketRule("user", "healthcare:rl:v1:unit:u", capacity=10.0, refill_rate=0.1)
        route_rule = BucketRule("route", "healthcare:rl:v1:unit:r", capacity=1.0, refill_rate=0.1)

        first = await limiter.evaluate([user_rule, route_rule], route_id="POST:/test")
        assert first.allowed is True
        second = await limiter.evaluate([user_rule, route_rule], route_id="POST:/test")
        assert second.allowed is False
        assert second.binding_policy == "route"

        # User bucket MUST still have 9 tokens (second blocked call deducted NOTHING)
        raw_tokens = float(await clean_redis.hget("healthcare:rl:v1:unit:u", "tokens"))
        assert 8.9 <= raw_tokens <= 9.1
    finally:
        await redis_mgr.close()
