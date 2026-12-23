"""Integration tests for login brute-force protection."""

from __future__ import annotations

import httpx
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_login_account_throttling_and_generic_errors(
    app_factory, clean_db, create_user_and_token
):
    app = app_factory(
        login_account_max_attempts=3,
        login_ip_max_attempts=50,
        login_max_failed_attempts=3,
        login_window_seconds=60,
        login_cooldown_seconds=60,
        auth_route_bucket_capacity=100.0,
        ip_bucket_capacity=100.0,
    )
    try:
        await create_user_and_token(email="victim@example.com", password="CorrectPassword!2027")
        transport = httpx.ASGITransport(app=app, client=("198.51.100.40", 9000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 3 failed attempts -> 401 generic
            for _ in range(3):
                r = await client.post(
                    "/api/v1/auth/login",
                    json={"email": "victim@example.com", "password": "WrongPassword!"},
                )
                assert r.status_code == 401
                assert r.json()["error"]["message"] == "Invalid email or password."

            # 4th attempt -> 429 throttled with Retry-After
            blocked = await client.post(
                "/api/v1/auth/login",
                json={"email": "victim@example.com", "password": "CorrectPassword!2027"},
            )
            assert blocked.status_code == 429
            assert int(blocked.headers["Retry-After"]) >= 1
            assert blocked.headers["Cache-Control"] == "no-store"

            # Nonexistent account returns identical generic 401 message
            ghost = await client.post(
                "/api/v1/auth/login",
                json={"email": "does-not-exist@example.com", "password": "WrongPassword!"},
            )
            assert ghost.status_code == 401
            assert ghost.json()["error"]["message"] == "Invalid email or password."
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()


@pytest.mark.asyncio
async def test_login_ip_limit_enforced_across_accounts(app_factory, clean_db):
    app = app_factory(
        login_account_max_attempts=10,
        login_ip_max_attempts=3,
        login_max_failed_attempts=10,
        login_window_seconds=60,
        auth_route_bucket_capacity=100.0,
        ip_bucket_capacity=100.0,
    )
    try:
        transport = httpx.ASGITransport(app=app, client=("198.51.100.41", 9000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            for i in range(3):
                r = await client.post(
                    "/api/v1/auth/login",
                    json={"email": f"acct{i}@example.com", "password": "WrongPassword!"},
                )
                assert r.status_code == 401
            blocked = await client.post(
                "/api/v1/auth/login",
                json={"email": "acct99@example.com", "password": "WrongPassword!"},
            )
            assert blocked.status_code == 429
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
