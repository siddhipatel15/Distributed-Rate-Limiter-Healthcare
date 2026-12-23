"""Appointment schemas."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    appointment_start: datetime = Field(..., examples=["2027-01-10T09:30:00Z"])
    client_operation_id: str = Field(
        ...,
        min_length=8,
        max_length=128,
        pattern=r"^[A-Za-z0-9._:-]+$",
        examples=["op-550e8400-e29b-41d4-a716-446655440000"],
        description="Stable client-generated identifier used for permanent duplicate prevention.",
    )

    @field_validator("appointment_start")
    @classmethod
    def require_timezone_aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("appointment_start must include timezone information (e.g. 'Z').")
        return value.astimezone(UTC)


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    clinic_id: uuid.UUID
    client_operation_id: str
    appointment_start: datetime
    appointment_end: datetime
    status: str
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime
