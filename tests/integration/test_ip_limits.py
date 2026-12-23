"""Integration tests for per-IP rate limiting."""

from __future__ import annotations

import httpx
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_per_ip_limits_are_isolated(app_factory, clean_db):
    app = app_factory(
        ip_bucket_capacity=2.0,
        ip_refill_tokens_per_second=0.05,
        default_route_bucket_capacity=100.0,
    )
    try:
        t1 = httpx.ASGITransport(app=app, client=("203.0.113.10", 1111))
        t2 = httpx.ASGITransport(app=app, client=("203.0.113.11", 1111))
        async with httpx.AsyncClient(transport=t1, base_url="http://test") as c1:
            assert (await c1.get("/api/v1/clinics")).status_code == 200
            assert (await c1.get("/api/v1/clinics")).status_code == 200
            assert (await c1.get("/api/v1/clinics")).status_code == 429

        async with httpx.AsyncClient(transport=t2, base_url="http://test") as c2:
            assert (await c2.get("/api/v1/clinics")).status_code == 200
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
