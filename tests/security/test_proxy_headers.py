"""Security tests for spoofed proxy forwarding headers and IPv4/IPv6 normalization."""

from __future__ import annotations

import httpx
import pytest
from app.utils.ip_address import normalize_ip

pytestmark = pytest.mark.security


def test_ipv4_mapped_ipv6_normalization():
    assert normalize_ip("::ffff:192.0.2.10") == "192.0.2.10"
    assert normalize_ip("2001:0db8:0000:0000::1") == "2001:db8::1"
    assert normalize_ip("invalid-ip") == "0.0.0.0"


@pytest.mark.asyncio
async def test_spoofed_forwarding_headers_ignored_from_untrusted_peer(app_factory, clean_db):
    app = app_factory(
        ip_bucket_capacity=2.0,
        ip_refill_tokens_per_second=0.05,
        trusted_proxy_ips="127.0.0.1",  # direct peer 203.0.113.50 is NOT trusted
    )
    try:
        transport = httpx.ASGITransport(app=app, client=("203.0.113.50", 12345))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get(
                "/api/v1/clinics",
                headers={"X-Forwarded-For": "10.1.1.1", "X-Real-IP": "10.1.1.1"},
            )
            r2 = await client.get(
                "/api/v1/clinics",
                headers={"X-Forwarded-For": "10.2.2.2", "X-Real-IP": "10.2.2.2"},
            )
            r3 = await client.get(
                "/api/v1/clinics",
                headers={"X-Forwarded-For": "10.3.3.3", "X-Real-IP": "10.3.3.3"},
            )
            # Attacker cannot bypass IP limit by rotating spoofed headers
            assert (r1.status_code, r2.status_code, r3.status_code) == (200, 200, 429)
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
