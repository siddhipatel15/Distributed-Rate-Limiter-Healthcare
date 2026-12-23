"""Clinic schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ClinicCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=160, examples=["Navrangpura Care Clinic"])
    address: str = Field(..., min_length=5, max_length=300, examples=["CG Road, Ahmedabad"])
    city: str = Field(..., min_length=2, max_length=80, examples=["Ahmedabad"])
    contact_number: str = Field(..., min_length=7, max_length=32, examples=["+91-79-2640-1001"])
    is_active: bool = True


class ClinicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    address: str
    city: str
    contact_number: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
