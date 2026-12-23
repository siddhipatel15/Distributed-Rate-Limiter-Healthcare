"""Integration tests for Redis failure handling (fail-closed default & optional read fail-open)."""

from __future__ import annotations

import httpx
import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_redis_failure_fails_closed_with_503(app_factory, clean_db, monkeypatch):
    app = app_factory(rate_limit_failure_mode="closed", fail_open_public_reads=False)
    try:

        async def _boom(*args, **kwargs):
            raise RedisConnectionError("Simulated Redis outage")

        monkeypatch.setattr(app.state.redis_manager, "eval_script", _boom)
        transport = httpx.ASGITransport(app=app, client=("198.51.100.60", 4000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "a@example.com", "password": "Password!123"},
            )
            assert r_login.status_code == 503
            assert r_login.headers.get("Cache-Control") == "no-store"

            r_clinics = await client.get("/api/v1/clinics")
            assert r_clinics.status_code == 503
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()


@pytest.mark.asyncio
async def test_redis_failure_optional_fail_open_only_for_low_risk_reads(
    app_factory, clean_db, monkeypatch
):
    app = app_factory(rate_limit_failure_mode="open", fail_open_public_reads=True)
    try:

        async def _boom(*args, **kwargs):
            raise RedisConnectionError("Simulated Redis outage")

        monkeypatch.setattr(app.state.redis_manager, "eval_script", _boom)
        transport = httpx.ASGITransport(app=app, client=("198.51.100.61", 4000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Low-risk public read succeeds with fail-open header
            r_read = await client.get("/api/v1/clinics")
            assert r_read.status_code == 200
            assert r_read.headers.get("X-RateLimit-Status") == "fail-open"

            # Login MUST still fail closed (503)
            r_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "a@example.com", "password": "Password!123"},
            )
            assert r_login.status_code == 503
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
