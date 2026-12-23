"""Verify Alembic migrations apply schema constraints and extensions cleanly."""

from __future__ import annotations

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_expected_tables_and_exclusion_constraint_exist(clean_db):
    tables = (
        (
            await clean_db.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
        )
        .scalars()
        .all()
    )
    expected = {
        "users",
        "clinics",
        "doctors",
        "appointments",
        "idempotency_records",
        "audit_logs",
    }
    assert expected.issubset(set(tables))

    constraints = (
        (
            await clean_db.execute(
                text("SELECT conname FROM pg_constraint WHERE conrelid = 'appointments'::regclass")
            )
        )
        .scalars()
        .all()
    )
    assert "ex_appointments_no_doctor_overlap" in constraints
    assert "uq_appointments_patient_client_op" in constraints
