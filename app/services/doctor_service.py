"""Doctor service with durable idempotent admin creation."""

from __future__ import annotations

import uuid

from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.idempotency.hashing import canonical_request_hash
from app.idempotency.service import IdempotencyService, IdempotentExecutionResult
from app.models.doctor import Doctor
from app.models.user import User
from app.repositories.clinic_repository import ClinicRepository
from app.repositories.doctor_repository import DoctorRepository
from app.schemas.doctor import DoctorCreate, DoctorOut
from app.services.audit_service import AuditService


class DoctorService:
    def __init__(
        self,
        *,
        doctor_repo: DoctorRepository | None = None,
        clinic_repo: ClinicRepository | None = None,
        idempotency_service: IdempotencyService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._doctors = doctor_repo or DoctorRepository()
        self._clinics = clinic_repo or ClinicRepository()
        self._idempotency = idempotency_service or IdempotencyService()
        self._audit = audit_service or AuditService()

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
        return await self._doctors.list_doctors(
            session,
            clinic_id=clinic_id,
            specialization=specialization,
            is_available=is_available,
            limit=limit,
            offset=offset,
        )

    async def get_doctor(self, session: AsyncSession, doctor_id: uuid.UUID) -> Doctor:
        doctor = await self._doctors.get_by_id(session, doctor_id)
        if doctor is None:
            raise NotFoundError(message="Doctor not found.", code="DOCTOR_NOT_FOUND")
        return doctor

    async def create_doctor(
        self,
        session: AsyncSession,
        *,
        actor: User,
        payload: DoctorCreate,
        idempotency_key: str,
        request_id: str,
        settings: Settings,
    ) -> IdempotentExecutionResult:
        scope = "POST:/api/v1/doctors"
        req_hash = canonical_request_hash(payload.model_dump(mode="json"))

        async def _action():
            clinic = await self._clinics.get_by_id(session, payload.clinic_id)
            if clinic is None or not clinic.is_active:
                raise NotFoundError(message="Active clinic not found.", code="CLINIC_NOT_FOUND")
            doctor = await self._doctors.create(
                session,
                clinic_id=payload.clinic_id,
                user_id=payload.user_id,
                full_name=payload.full_name,
                specialization=payload.specialization,
                consultation_duration=payload.consultation_duration,
                is_available=payload.is_available,
            )
            await self._audit.record(
                session,
                user_id=actor.id,
                action="doctor.created",
                resource_type="doctor",
                resource_id=str(doctor.id),
                request_id=request_id,
                metadata={
                    "clinic_id": str(doctor.clinic_id),
                    "specialization": doctor.specialization,
                },
            )
            body = jsonable_encoder(DoctorOut.model_validate(doctor))
            return 201, body, doctor.id

        try:
            result = await self._idempotency.execute(
                session,
                user_id=actor.id,
                operation_scope=scope,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                retention_hours=settings.idempotency_retention_hours,
                instance_id=settings.instance_id,
                action=_action,
            )
            await session.commit()
            return result
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError(
                message="Doctor could not be created due to a conflicting record.",
                code="DOCTOR_CONFLICT",
            ) from exc
        except Exception:
            await session.rollback()
            raise
