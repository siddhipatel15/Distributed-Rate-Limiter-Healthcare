"""Integration tests for durable PostgreSQL idempotency and cache-expiry replay."""

from __future__ import annotations

import datetime as dt

import pytest
from app.models.appointment import Appointment
from app.models.idempotency import IdempotencyRecord
from sqlalchemy import delete, func, select

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_idempotency_replay_conflict_user_isolation_and_durable_recovery(
    client, clean_db, clean_redis, seed_clinic_and_doctor, create_user_and_token
):
    clinic, doctor = seed_clinic_and_doctor
    u1, token1 = await create_user_and_token(email="idem1@example.com")
    _, token2 = await create_user_and_token(email="idem2@example.com")

    slot1 = (dt.datetime.now(dt.UTC) + dt.timedelta(days=7)).replace(
        hour=9, minute=0, second=0, microsecond=0
    )
    payload = {
        "doctor_id": str(doctor.id),
        "clinic_id": str(clinic.id),
        "appointment_start": slot1.isoformat(),
        "client_operation_id": "op-stable-idem-001",
    }

    # Missing Idempotency-Key -> 400
    missing = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}"},
        json=payload,
    )
    assert missing.status_code == 400

    # First creation -> 201
    r1 = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "shared-key-0001"},
        json=payload,
    )
    assert r1.status_code == 201
    assert "Idempotency-Replayed" not in r1.headers
    appt_id = r1.json()["data"]["id"]

    # Same key + same payload -> replayed 201 with Idempotency-Replayed: true
    r2 = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "shared-key-0001"},
        json=payload,
    )
    assert r2.status_code == 201
    assert r2.headers.get("Idempotency-Replayed") == "true"
    assert r2.json()["data"]["id"] == appt_id

    # Same key + different payload -> 409 Conflict
    diff_payload = {**payload, "appointment_start": (slot1 + dt.timedelta(hours=1)).isoformat()}
    r_conflict = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "shared-key-0001"},
        json=diff_payload,
    )
    assert r_conflict.status_code == 409

    # Same key from DIFFERENT user -> independent operation
    u2_payload = {
        **payload,
        "appointment_start": (slot1 + dt.timedelta(hours=2)).isoformat(),
        "client_operation_id": "op-stable-idem-u2-001",
    }
    r_u2 = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token2}", "Idempotency-Key": "shared-key-0001"},
        json=u2_payload,
    )
    assert r_u2.status_code == 201
    assert r_u2.json()["data"]["id"] != appt_id

    # Flush Redis + delete idempotency cache row; durable client_operation_id still deduplicates
    await clean_redis.flushdb()
    await clean_db.execute(delete(IdempotencyRecord))
    await clean_db.commit()

    r_after_expiry = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {token1}", "Idempotency-Key": "brand-new-key-9999"},
        json=payload,
    )
    assert r_after_expiry.status_code == 201
    assert r_after_expiry.json()["data"]["id"] == appt_id

    count_u1 = (
        await clean_db.execute(
            select(func.count(Appointment.id)).where(Appointment.patient_id == u1.id)
        )
    ).scalar_one()
    assert count_u1 == 1
