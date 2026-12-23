"""Doctor schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DoctorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clinic_id: uuid.UUID
    user_id: uuid.UUID | None = None
    full_name: str = Field(..., min_length=2, max_length=120, examples=["Dr. Meera Shah"])
    specialization: str = Field(..., min_length=2, max_length=100, examples=["Cardiology"])
    consultation_duration: int = Field(default=30, ge=5, le=240)
    is_available: bool = True


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    clinic_id: uuid.UUID
    user_id: uuid.UUID | None
    full_name: str
    specialization: str
    consultation_duration: int
    is_available: bool
    created_at: datetime
    updated_at: datetime
