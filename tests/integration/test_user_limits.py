"""Integration tests for per-user rate limiting and isolation."""

from __future__ import annotations

import httpx
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_per_user_rate_limit_and_isolation(app_factory, clean_db, create_user_and_token):
    app = app_factory(
        user_bucket_capacity=3.0,
        user_refill_tokens_per_second=0.05,
        ip_bucket_capacity=100.0,
        default_route_bucket_capacity=100.0,
    )
    try:
        _, token1 = await create_user_and_token(email="u1@example.com")
        _, token2 = await create_user_and_token(email="u2@example.com")

        transport = httpx.ASGITransport(app=app, client=("198.51.100.20", 1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            codes_u1 = [
                (
                    await client.get(
                        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token1}"}
                    )
                ).status_code
                for _ in range(4)
            ]
            assert codes_u1 == [200, 200, 200, 429]

            # User 2 sharing the exact same IP is unaffected
            r_u2 = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {token2}"}
            )
            assert r_u2.status_code == 200

            # Verify 429 envelope and headers
            r_blocked = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {token1}"}
            )
            assert r_blocked.status_code == 429
            assert int(r_blocked.headers["Retry-After"]) >= 1
            assert "X-RateLimit-Limit" in r_blocked.headers
            assert r_blocked.headers["X-RateLimit-Remaining"] == "0"
            assert r_blocked.headers["Cache-Control"] == "no-store"
            body = r_blocked.json()
            assert body["success"] is False
            assert body["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
