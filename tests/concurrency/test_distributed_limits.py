"""Distributed enforcement across two independent FastAPI app instances sharing Redis."""

from __future__ import annotations

import asyncio
import math
import time

import httpx
import pytest

pytestmark = pytest.mark.concurrency


@pytest.mark.asyncio
async def test_shared_user_and_route_limits_across_two_instances(
    app_factory, clean_db, create_user_and_token
):
    capacity = 8.0
    refill_rate = 0.05
    app1 = app_factory(
        instance_id="api-1",
        user_bucket_capacity=capacity,
        user_refill_tokens_per_second=refill_rate,
        ip_bucket_capacity=500.0,
        default_route_bucket_capacity=500.0,
    )
    app2 = app_factory(
        instance_id="api-2",
        user_bucket_capacity=capacity,
        user_refill_tokens_per_second=refill_rate,
        ip_bucket_capacity=500.0,
        default_route_bucket_capacity=500.0,
    )
    try:
        _, token = await create_user_and_token(email="dist@example.com")
        headers = {"Authorization": f"Bearer {token}"}

        t1 = httpx.ASGITransport(app=app1, client=("198.51.100.80", 1111))
        t2 = httpx.ASGITransport(app=app2, client=("198.51.100.81", 2222))
        async with (
            httpx.AsyncClient(transport=t1, base_url="http://api1") as c1,
            httpx.AsyncClient(transport=t2, base_url="http://api2") as c2,
        ):
            gate = asyncio.Event()

            async def _call(idx: int):
                await gate.wait()
                client = c1 if idx % 2 == 0 else c2
                return (await client.get("/api/v1/auth/me", headers=headers)).status_code

            tasks = [asyncio.create_task(_call(i)) for i in range(60)]
            start = time.perf_counter()
            gate.set()
            codes = await asyncio.gather(*tasks)
            elapsed = time.perf_counter() - start

        allowed = sum(1 for c in codes if c == 200)
        rejected = sum(1 for c in codes if c == 429)
        max_bound = math.floor(capacity + refill_rate * elapsed)

        assert allowed + rejected == 60
        assert allowed <= max_bound
        assert rejected >= 60 - max_bound
    finally:
        for app in (app1, app2):
            await app.state.redis_manager.close()
            await app.state.db_manager.dispose()
