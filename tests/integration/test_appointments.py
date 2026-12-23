"""Integration tests for appointments, overlap exclusion, and idempotent cancellation."""

from __future__ import annotations

import datetime as dt

import pytest
from app.models.audit_log import AuditLog
from sqlalchemy import func, select

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_appointment_overlap_and_idempotent_cancel(
    client, clean_db, seed_clinic_and_doctor, create_user_and_token
):
    clinic, doctor = seed_clinic_and_doctor
    _, token1 = await create_user_and_token(email="p1@example.com")
    _, token2 = await create_user_and_token(email="p2@example.com")

    slot = (dt.datetime.now(dt.UTC) + dt.timedelta(days=5)).replace(
        hour=10, minute=0, second=0, microsecond=0
    )

    r1 = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "book-key-0001"},
        json={
            "doctor_id": str(doctor.id),
            "clinic_id": str(clinic.id),
            "appointment_start": slot.isoformat(),
            "client_operation_id": "op-book-0001",
        },
    )
    assert r1.status_code == 201
    appt_id = r1.json()["data"]["id"]

    # Overlapping slot for same doctor from another patient -> 409 via PostgreSQL EXCLUDE constraint
    r_overlap = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token2}", "Idempotency-Key": "book-key-0002"},
        json={
            "doctor_id": str(doctor.id),
            "clinic_id": str(clinic.id),
            "appointment_start": (slot + dt.timedelta(minutes=15)).isoformat(),
            "client_operation_id": "op-book-0002",
        },
    )
    assert r_overlap.status_code == 409
    assert r_overlap.json()["error"]["code"] == "APPOINTMENT_SLOT_UNAVAILABLE"

    # Cancel twice -> idempotent 200, only ONE cancellation audit event
    c1 = await client.post(
        f"/api/v1/appointments/{appt_id}/cancel",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "cancel-key-0001"},
    )
    c2 = await client.post(
        f"/api/v1/appointments/{appt_id}/cancel",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "cancel-key-0002"},
    )
    assert c1.status_code == 200 and c1.json()["data"]["status"] == "cancelled"
    assert c2.status_code == 200 and c2.json()["data"]["status"] == "cancelled"

    audit_count = (
        await clean_db.execute(
            select(func.count(AuditLog.id)).where(
                AuditLog.action == "appointment.cancelled",
                AuditLog.resource_id == appt_id,
            )
        )
    ).scalar_one()
    assert audit_count == 1
