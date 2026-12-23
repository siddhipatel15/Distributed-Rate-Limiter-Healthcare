"""Doctor repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor


class DoctorRepository:
    async def get_by_id(self, session: AsyncSession, doctor_id: uuid.UUID) -> Doctor | None:
        stmt = select(Doctor).where(Doctor.id == doctor_id)
        return (await session.execute(stmt)).scalar_one_or_none()

    async def list_doctors(
        self,
        session: AsyncSession,
        *,
        clinic_id: uuid.UUID | None = None,
        specialization: str | None = None,
        is_available: bool | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Doctor], int]:
        filters = []
        if clinic_id is not None:
            filters.append(Doctor.clinic_id == clinic_id)
        if specialization:
            filters.append(func.lower(Doctor.specialization) == specialization.strip().lower())
        if is_available is not None:
            filters.append(Doctor.is_available == is_available)

        count_stmt = select(func.count(Doctor.id)).where(*filters)
        total = int((await session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Doctor)
            .where(*filters)
            .order_by(Doctor.full_name.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await session.execute(stmt)).scalars().all())
        return items, total

    async def create(
        self,
        session: AsyncSession,
        *,
        clinic_id: uuid.UUID,
        user_id: uuid.UUID | None,
        full_name: str,
        specialization: str,
        consultation_duration: int,
        is_available: bool = True,
    ) -> Doctor:
        doctor = Doctor(
            clinic_id=clinic_id,
            user_id=user_id,
            full_name=full_name.strip(),
            specialization=specialization.strip(),
            consultation_duration=consultation_duration,
            is_available=is_available,
        )
        session.add(doctor)
        await session.flush()
        return doctor
