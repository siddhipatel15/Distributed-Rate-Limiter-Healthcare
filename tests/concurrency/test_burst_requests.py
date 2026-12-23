"""Concurrency test proving 100 simultaneous requests cannot exceed token bucket bound."""

from __future__ import annotations

import asyncio
import math
import time

import httpx
import pytest

pytestmark = pytest.mark.concurrency


@pytest.mark.asyncio
async def test_100_concurrent_burst_requests_respect_bucket_bound(app_factory, clean_db):
    capacity = 10.0
    refill_rate = 0.05  # minimal deterministic refill during short burst
    app = app_factory(
        doctors_bucket_capacity=capacity,
        doctors_refill_tokens_per_second=refill_rate,
        ip_bucket_capacity=500.0,
        ip_refill_tokens_per_second=5.0,
    )
    try:
        transport = httpx.ASGITransport(app=app, client=("198.51.100.70", 5000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            gate = asyncio.Event()

            async def _call():
                await gate.wait()
                return (await client.get("/api/v1/doctors")).status_code

            tasks = [asyncio.create_task(_call()) for _ in range(100)]
            start = time.perf_counter()
            gate.set()
            codes = await asyncio.gather(*tasks)
            elapsed = time.perf_counter() - start

        allowed = sum(1 for c in codes if c == 200)
        rejected = sum(1 for c in codes if c == 429)
        max_bound = math.floor(capacity + refill_rate * elapsed)

        assert allowed + rejected == 100
        assert allowed <= max_bound
        assert allowed >= int(capacity)
        assert rejected == 100 - allowed
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
