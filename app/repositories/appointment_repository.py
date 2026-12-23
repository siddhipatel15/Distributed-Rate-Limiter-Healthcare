"""Appointment repository."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus


class AppointmentRepository:
    async def get_by_id(
        self,
        session: AsyncSession,
        appointment_id: uuid.UUID,
        *,
        for_update: bool = False,
    ) -> Appointment | None:
        stmt = select(Appointment).where(Appointment.id == appointment_id)
        if for_update:
            stmt = stmt.with_for_update()
        return (await session.execute(stmt)).scalar_one_or_none()

    async def get_by_patient_and_operation(
        self,
        session: AsyncSession,
        *,
        patient_id: uuid.UUID,
        client_operation_id: str,
    ) -> Appointment | None:
        stmt = select(Appointment).where(
            Appointment.patient_id == patient_id,
            Appointment.client_operation_id == client_operation_id,
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def list_appointments(
        self,
        session: AsyncSession,
        *,
        patient_id: uuid.UUID | None = None,
        doctor_id: uuid.UUID | None = None,
        status: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Appointment], int]:
        filters = []
        if patient_id is not None:
            filters.append(Appointment.patient_id == patient_id)
        if doctor_id is not None:
            filters.append(Appointment.doctor_id == doctor_id)
        if status:
            filters.append(Appointment.status == status.strip().lower())

        count_stmt = select(func.count(Appointment.id)).where(*filters)
        total = int((await session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Appointment)
            .where(*filters)
            .order_by(Appointment.appointment_start.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await session.execute(stmt)).scalars().all())
        return items, total

    async def create(
        self,
        session: AsyncSession,
        *,
        patient_id: uuid.UUID,
        doctor_id: uuid.UUID,
        clinic_id: uuid.UUID,
        client_operation_id: str,
        operation_request_hash: str,
        appointment_start: datetime,
        appointment_end: datetime,
    ) -> Appointment:
        appointment = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            clinic_id=clinic_id,
            client_operation_id=client_operation_id,
            operation_request_hash=operation_request_hash,
            appointment_start=appointment_start,
            appointment_end=appointment_end,
            status=AppointmentStatus.SCHEDULED.value,
        )
        session.add(appointment)
        await session.flush()
        return appointment
