"""Integration tests for health/readiness/metrics, admin CRUD, and listing filters."""

from __future__ import annotations

import uuid

import pytest
from app.models.user import UserRole

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_health_ready_and_metrics_endpoints(client):
    h = await client.get("/health")
    assert h.status_code == 200
    assert h.json()["data"]["status"] == "ok"

    r = await client.get("/ready")
    assert r.status_code == 200
    assert r.json()["data"]["dependencies"] == {"postgres": "ok", "redis": "ok"}

    # External testclient IP (198.51.100.10) is not in metrics_allowed_ips -> 403
    m_denied = await client.get("/metrics")
    assert m_denied.status_code == 403


@pytest.mark.asyncio
async def test_admin_clinic_and_doctor_idempotent_creation_and_listing(
    client, create_user_and_token
):
    _, admin_token = await create_user_and_token(
        email="admin-crud@example.com", role=UserRole.ADMIN.value
    )
    auth = {"Authorization": f"Bearer {admin_token}"}

    # Create clinic (with replay)
    clinic_payload = {
        "name": "Bopal Test Clinic",
        "address": "South Bopal Main Road, Ahmedabad",
        "city": "Ahmedabad",
        "contact_number": "+91-79-5555-1234",
    }
    c1 = await client.post(
        "/api/v1/clinics",
        headers={**auth, "Idempotency-Key": "clinic-crud-001"},
        json=clinic_payload,
    )
    c2 = await client.post(
        "/api/v1/clinics",
        headers={**auth, "Idempotency-Key": "clinic-crud-001"},
        json=clinic_payload,
    )
    assert c1.status_code == 201 and c2.status_code == 201
    assert c2.headers.get("Idempotency-Replayed") == "true"
    clinic_id = c1.json()["data"]["id"]

    # Fetch & list clinics
    cg = await client.get(f"/api/v1/clinics/{clinic_id}")
    assert cg.status_code == 200
    cl = await client.get("/api/v1/clinics", params={"city": "Ahmedabad"})
    assert cl.status_code == 200 and cl.json()["data"]["total"] >= 1
    assert (await client.get(f"/api/v1/clinics/{uuid.uuid4()}")).status_code == 404

    # Create doctor & list
    d1 = await client.post(
        "/api/v1/doctors",
        headers={**auth, "Idempotency-Key": "doctor-crud-001"},
        json={
            "clinic_id": clinic_id,
            "full_name": "Dr. Test Ortho",
            "specialization": "Orthopedics",
            "consultation_duration": 25,
        },
    )
    assert d1.status_code == 201
    doc_id = d1.json()["data"]["id"]
    dg = await client.get(f"/api/v1/doctors/{doc_id}")
    assert dg.status_code == 200
    dl = await client.get(
        "/api/v1/doctors",
        params={"clinic_id": clinic_id, "specialization": "Orthopedics", "is_available": True},
    )
    assert dl.status_code == 200 and dl.json()["data"]["total"] == 1
