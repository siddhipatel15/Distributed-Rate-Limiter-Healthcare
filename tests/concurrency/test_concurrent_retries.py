"""Concurrency test verifying duplicate appointment retries create exactly ONE DB row."""

from __future__ import annotations

import asyncio
import datetime as dt

import httpx
import pytest
from app.models.appointment import Appointment
from app.models.audit_log import AuditLog
from sqlalchemy import func, select

pytestmark = pytest.mark.concurrency


@pytest.mark.asyncio
async def test_concurrent_duplicate_appointment_retries_create_single_row(
    app_factory, clean_db, seed_clinic_and_doctor, create_user_and_token
):
    clinic, doctor = seed_clinic_and_doctor
    app1 = app_factory(
        instance_id="api-1",
        user_bucket_capacity=50.0,
        appointment_bucket_capacity=50.0,
        ip_bucket_capacity=100.0,
    )
    app2 = app_factory(
        instance_id="api-2",
        user_bucket_capacity=50.0,
        appointment_bucket_capacity=50.0,
        ip_bucket_capacity=100.0,
    )
    try:
        user, token = await create_user_and_token(email="retryconc@example.com")
        slot = (dt.datetime.now(dt.UTC) + dt.timedelta(days=12)).replace(
            hour=11, minute=0, second=0, microsecond=0
        )
        payload = {
            "doctor_id": str(doctor.id),
            "clinic_id": str(clinic.id),
            "appointment_start": slot.isoformat(),
            "client_operation_id": "op-concurrent-unique-001",
        }
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": "idem-concurrent-001"}

        t1 = httpx.ASGITransport(app=app1, client=("198.51.100.95", 1001))
        t2 = httpx.ASGITransport(app=app2, client=("198.51.100.95", 1002))
        async with (
            httpx.AsyncClient(transport=t1, base_url="http://api1") as c1,
            httpx.AsyncClient(transport=t2, base_url="http://api2") as c2,
        ):
            gate = asyncio.Event()

            async def _submit(idx: int):
                await gate.wait()
                client = c1 if idx % 2 == 0 else c2
                return await client.post("/api/v1/appointments", json=payload, headers=headers)

            tasks = [asyncio.create_task(_submit(i)) for i in range(12)]
            gate.set()
            responses = await asyncio.gather(*tasks)

        assert all(r.status_code == 201 for r in responses)
        returned_ids = {r.json()["data"]["id"] for r in responses}
        assert len(returned_ids) == 1

        # Verify authoritative PostgreSQL row counts
        async with app1.state.db_manager.session_factory() as verify_db:
            appt_count = (
                await verify_db.execute(
                    select(func.count(Appointment.id)).where(Appointment.patient_id == user.id)
                )
            ).scalar_one()
            audit_count = (
                await verify_db.execute(
                    select(func.count(AuditLog.id)).where(AuditLog.action == "appointment.created")
                )
            ).scalar_one()
        assert appt_count == 1
        assert audit_count == 1
    finally:
        for app in (app1, app2):
            await app.state.redis_manager.close()
            await app.state.db_manager.dispose()
