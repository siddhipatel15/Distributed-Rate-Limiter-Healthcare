"""Concurrency test ensuring atomic pre-verification login attempt reservation."""

from __future__ import annotations

import asyncio

import httpx
import pytest

pytestmark = pytest.mark.concurrency


@pytest.mark.asyncio
async def test_concurrent_login_attempts_cannot_bypass_limit(
    app_factory, clean_db, create_user_and_token
):
    max_attempts = 5
    app = app_factory(
        login_account_max_attempts=max_attempts,
        login_ip_max_attempts=100,
        login_max_failed_attempts=5,
        login_window_seconds=60,
        auth_route_bucket_capacity=100.0,
        ip_bucket_capacity=100.0,
    )
    try:
        await create_user_and_token(email="burstlogin@example.com", password="CorrectPassword!2027")
        transport = httpx.ASGITransport(app=app, client=("198.51.100.90", 7000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            gate = asyncio.Event()

            async def _attempt():
                await gate.wait()
                return (
                    await client.post(
                        "/api/v1/auth/login",
                        json={"email": "burstlogin@example.com", "password": "WrongPassword!"},
                    )
                ).status_code

            tasks = [asyncio.create_task(_attempt()) for _ in range(25)]
            gate.set()
            codes = await asyncio.gather(*tasks)

        unauth_count = sum(1 for c in codes if c == 401)
        throttled_count = sum(1 for c in codes if c == 429)
        assert unauth_count == max_attempts
        assert throttled_count == 25 - max_attempts
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
