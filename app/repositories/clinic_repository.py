"""Clinic repository."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.clinic import Clinic


class ClinicRepository:
    async def get_by_id(self, session: AsyncSession, clinic_id: uuid.UUID) -> Clinic | None:
        stmt = select(Clinic).where(Clinic.id == clinic_id)
        return (await session.execute(stmt)).scalar_one_or_none()

    async def list_clinics(
        self,
        session: AsyncSession,
        *,
        city: str | None = None,
        is_active: bool | None = True,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Clinic], int]:
        filters = []
        if city:
            filters.append(func.lower(Clinic.city) == city.strip().lower())
        if is_active is not None:
            filters.append(Clinic.is_active == is_active)

        count_stmt = select(func.count(Clinic.id)).where(*filters)
        total = int((await session.execute(count_stmt)).scalar_one())

        stmt = (
            select(Clinic).where(*filters).order_by(Clinic.name.asc()).limit(limit).offset(offset)
        )
        items = list((await session.execute(stmt)).scalars().all())
        return items, total

    async def create(
        self,
        session: AsyncSession,
        *,
        name: str,
        address: str,
        city: str,
        contact_number: str,
        is_active: bool = True,
    ) -> Clinic:
        clinic = Clinic(
            name=name.strip(),
            address=address.strip(),
            city=city.strip(),
            contact_number=contact_number.strip(),
            is_active=is_active,
        )
        session.add(clinic)
        await session.flush()
        return clinic
