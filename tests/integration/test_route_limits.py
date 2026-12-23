"""Integration tests for per-route policies and route template normalization."""

from __future__ import annotations

import uuid

import httpx
import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_different_doctor_ids_share_normalized_route_bucket(app_factory, clean_db):
    app = app_factory(
        doctors_bucket_capacity=2.0,
        doctors_refill_tokens_per_second=0.05,
        ip_bucket_capacity=100.0,
    )
    try:
        transport = httpx.ASGITransport(app=app, client=("198.51.100.30", 5000))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get(f"/api/v1/doctors/{uuid.uuid4()}")
            r2 = await client.get(f"/api/v1/doctors/{uuid.uuid4()}")
            r3 = await client.get(f"/api/v1/doctors/{uuid.uuid4()}")
            assert (r1.status_code, r2.status_code, r3.status_code) == (404, 404, 429)

            # Separate route template (clinics) remains unaffected
            r_clinic = await client.get("/api/v1/clinics")
            assert r_clinic.status_code == 200
    finally:
        await app.state.redis_manager.close()
        await app.state.db_manager.dispose()
