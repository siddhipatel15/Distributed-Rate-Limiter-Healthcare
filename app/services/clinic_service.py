"""Clinic service with durable idempotent admin creation."""

from __future__ import annotations

import uuid

from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.idempotency.hashing import canonical_request_hash
from app.idempotency.service import IdempotencyService, IdempotentExecutionResult
from app.models.clinic import Clinic
from app.models.user import User
from app.repositories.clinic_repository import ClinicRepository
from app.schemas.clinic import ClinicCreate, ClinicOut
from app.services.audit_service import AuditService


class ClinicService:
    def __init__(
        self,
        *,
        clinic_repo: ClinicRepository | None = None,
        idempotency_service: IdempotencyService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._clinics = clinic_repo or ClinicRepository()
        self._idempotency = idempotency_service or IdempotencyService()
        self._audit = audit_service or AuditService()

    async def list_clinics(
        self,
        session: AsyncSession,
        *,
        city: str | None = None,
        is_active: bool | None = True,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Clinic], int]:
        return await self._clinics.list_clinics(
            session, city=city, is_active=is_active, limit=limit, offset=offset
        )

    async def get_clinic(self, session: AsyncSession, clinic_id: uuid.UUID) -> Clinic:
        clinic = await self._clinics.get_by_id(session, clinic_id)
        if clinic is None:
            raise NotFoundError(message="Clinic not found.", code="CLINIC_NOT_FOUND")
        return clinic

    async def create_clinic(
        self,
        session: AsyncSession,
        *,
        actor: User,
        payload: ClinicCreate,
        idempotency_key: str,
        request_id: str,
        settings: Settings,
    ) -> IdempotentExecutionResult:
        scope = "POST:/api/v1/clinics"
        req_hash = canonical_request_hash(payload.model_dump(mode="json"))

        async def _action():
            clinic = await self._clinics.create(
                session,
                name=payload.name,
                address=payload.address,
                city=payload.city,
                contact_number=payload.contact_number,
                is_active=payload.is_active,
            )
            await self._audit.record(
                session,
                user_id=actor.id,
                action="clinic.created",
                resource_type="clinic",
                resource_id=str(clinic.id),
                request_id=request_id,
                metadata={"city": clinic.city},
            )
            body = jsonable_encoder(ClinicOut.model_validate(clinic))
            return 201, body, clinic.id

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
        except Exception:
            await session.rollback()
            raise
