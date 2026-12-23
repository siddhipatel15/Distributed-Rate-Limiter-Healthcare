"""Security tests for RBAC, resource ownership, and parameterized query safety."""

from __future__ import annotations

import datetime as dt

import pytest
from app.models.user import UserRole

pytestmark = pytest.mark.security


@pytest.mark.asyncio
async def test_patient_cannot_create_clinic_or_read_other_patients_appointment(
    client, seed_clinic_and_doctor, create_user_and_token
):
    clinic, doctor = seed_clinic_and_doctor
    _, p1_token = await create_user_and_token(
        email="owner@example.com", role=UserRole.PATIENT.value
    )
    _, p2_token = await create_user_and_token(
        email="other@example.com", role=UserRole.PATIENT.value
    )

    # Patient forbidden from admin clinic creation
    forb = await client.post(
        "/api/v1/clinics",
        headers={"Authorization": f"Bearer {p1_token}", "Idempotency-Key": "clinic-key-0001"},
        json={
            "name": "Unauthorized Clinic",
            "address": "123 Street, Ahmedabad",
            "city": "Ahmedabad",
            "contact_number": "+91-79-1111-2222",
        },
    )
    assert forb.status_code == 403

    # Patient 1 creates appointment
    slot = (dt.datetime.now(dt.UTC) + dt.timedelta(days=8)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )
    created = await client.post(
        "/api/v1/appointments",
        headers={"Authorization": f"Bearer {p1_token}", "Idempotency-Key": "own-key-0001"},
        json={
            "doctor_id": str(doctor.id),
            "clinic_id": str(clinic.id),
            "appointment_start": slot.isoformat(),
            "client_operation_id": "op-own-0001",
        },
    )
    assert created.status_code == 201
    appt_id = created.json()["data"]["id"]

    # Patient 2 cannot read or cancel Patient 1's appointment
    r_read = await client.get(
        f"/api/v1/appointments/{appt_id}",
        headers={"Authorization": f"Bearer {p2_token}"},
    )
    r_cancel = await client.post(
        f"/api/v1/appointments/{appt_id}/cancel",
        headers={"Authorization": f"Bearer {p2_token}"},
    )
    assert r_read.status_code == 403
    assert r_cancel.status_code == 403


@pytest.mark.asyncio
async def test_sql_injection_like_filter_handled_safely(client):
    resp = await client.get("/api/v1/doctors", params={"specialization": "' OR 1=1; --"})
    assert resp.status_code == 200
    assert resp.json()["data"]["items"] == []
