"""Appointment ORM model with durable operation idempotency and overlap protection."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AppointmentStatus(StrEnum):
    SCHEDULED = "scheduled"
    CONFIRMED = "confirmed"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Appointment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Patient appointment enforcing clinic consistency, idempotency, and non-overlap."""

    __tablename__ = "appointments"
    __table_args__ = (
        UniqueConstraint(
            "patient_id",
            "client_operation_id",
            name="uq_appointments_patient_client_op",
        ),
        ForeignKeyConstraint(
            ["doctor_id", "clinic_id"],
            ["doctors.id", "doctors.clinic_id"],
            name="fk_appointments_doctor_clinic",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "appointment_end > appointment_start",
            name="ck_appointments_time_range",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'confirmed', 'completed', 'cancelled')",
            name="ck_appointments_status",
        ),
        ExcludeConstraint(
            ("doctor_id", "="),
            (text("tstzrange(appointment_start, appointment_end, '[)')"), "&&"),
            name="ex_appointments_no_doctor_overlap",
            using="gist",
            where=text("status IN ('scheduled', 'confirmed')"),
        ),
        Index("ix_appointments_patient_id", "patient_id"),
        Index("ix_appointments_doctor_id", "doctor_id"),
        Index("ix_appointments_status", "status"),
        Index("ix_appointments_start", "appointment_start"),
        Index("ix_appointments_doctor_start", "doctor_id", "appointment_start"),
    )

    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    clinic_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    client_operation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    operation_request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    appointment_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    appointment_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=AppointmentStatus.SCHEDULED.value
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    patient = relationship("User", back_populates="appointments", lazy="raise")
