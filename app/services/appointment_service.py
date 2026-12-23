"""Appointment booking & cancellation service with durable idempotency."""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.idempotency.hashing import canonical_request_hash
from app.idempotency.service import IdempotencyService, IdempotentExecutionResult
from app.models.appointment import Appointment, AppointmentStatus
from app.models.user import User, UserRole
from app.monitoring.metrics import DB_TRANSACTION_FAILURES_TOTAL, IDEMPOTENCY_EVENTS_TOTAL
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.clinic_repository import ClinicRepository
from app.repositories.doctor_repository import DoctorRepository
from app.schemas.appointment import AppointmentCreate, AppointmentOut
from app.services.audit_service import AuditService
from app.utils.datetime import utc_now


class AppointmentService:
    def __init__(
        self,
        *,
        appointment_repo: AppointmentRepository | None = None,
        doctor_repo: DoctorRepository | None = None,
        clinic_repo: ClinicRepository | None = None,
        idempotency_service: IdempotencyService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._appointments = appointment_repo or AppointmentRepository()
        self._doctors = doctor_repo or DoctorRepository()
        self._clinics = clinic_repo or ClinicRepository()
        self._idempotency = idempotency_service or IdempotencyService()
        self._audit = audit_service or AuditService()

    async def create_appointment(
        self,
        session: AsyncSession,
        *,
        patient: User,
        payload: AppointmentCreate,
        idempotency_key: str,
        request_id: str,
        settings: Settings,
    ) -> IdempotentExecutionResult:
        """Create an appointment with two-layer duplicate prevention:

        1. `idempotency_records` keyed by (user_id, scope, Idempotency-Key).
        2. Permanent `appointments` unique constraint on (patient_id, client_operation_id)
           with stored `operation_request_hash` for replay after cache expiry.
        3. PostgreSQL GiST exclusion constraint preventing overlapping doctor slots.
        """
        scope = "POST:/api/v1/appointments"
        req_hash = canonical_request_hash(payload.model_dump(mode="json"))

        async def _action():
            # Long-term duplicate check even if idempotency_records cache row expired.
            existing_op = await self._appointments.get_by_patient_and_operation(
                session,
                patient_id=patient.id,
                client_operation_id=payload.client_operation_id,
            )
            if existing_op is not None:
                if existing_op.operation_request_hash != req_hash:
                    IDEMPOTENCY_EVENTS_TOTAL.labels(
                        event="conflict",
                        operation_scope=scope,
                        instance_id=settings.instance_id,
                    ).inc()
                    raise ConflictError(
                        message=(
                            "client_operation_id was already used with a different request payload."
                        ),
                        code="CLIENT_OPERATION_ID_CONFLICT",
                    )
                IDEMPOTENCY_EVENTS_TOTAL.labels(
                    event="replay_durable",
                    operation_scope=scope,
                    instance_id=settings.instance_id,
                ).inc()
                body = jsonable_encoder(AppointmentOut.model_validate(existing_op))
                return 201, body, existing_op.id

            if payload.appointment_start <= utc_now():
                raise BadRequestError(
                    message="Appointment start time must be in the future.",
                    code="INVALID_APPOINTMENT_TIME",
                )

            clinic = await self._clinics.get_by_id(session, payload.clinic_id)
            if clinic is None or not clinic.is_active:
                raise NotFoundError(
                    message="Clinic not found or inactive.", code="CLINIC_NOT_FOUND"
                )

            doctor = await self._doctors.get_by_id(session, payload.doctor_id)
            if doctor is None or not doctor.is_available:
                raise NotFoundError(
                    message="Doctor not found or unavailable.", code="DOCTOR_NOT_FOUND"
                )
            if doctor.clinic_id != clinic.id:
                raise BadRequestError(
                    message="Selected doctor does not practice at the specified clinic.",
                    code="DOCTOR_CLINIC_MISMATCH",
                )

            appointment_end = payload.appointment_start + timedelta(
                minutes=doctor.consultation_duration
            )
            appointment = await self._appointments.create(
                session,
                patient_id=patient.id,
                doctor_id=doctor.id,
                clinic_id=clinic.id,
                client_operation_id=payload.client_operation_id,
                operation_request_hash=req_hash,
                appointment_start=payload.appointment_start,
                appointment_end=appointment_end,
            )
            await self._audit.record(
                session,
                user_id=patient.id,
                action="appointment.created",
                resource_type="appointment",
                resource_id=str(appointment.id),
                request_id=request_id,
                metadata={
                    "doctor_id": str(doctor.id),
                    "clinic_id": str(clinic.id),
                    "status": appointment.status,
                },
            )
            body = jsonable_encoder(AppointmentOut.model_validate(appointment))
            return 201, body, appointment.id

        try:
            result = await self._idempotency.execute(
                session,
                user_id=patient.id,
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
            err_msg = str(exc.orig).lower() if exc.orig else str(exc).lower()
            if "ex_appointments_no_doctor_overlap" in err_msg or "exclusion" in err_msg:
                raise ConflictError(
                    message="The selected doctor already has an appointment during this time slot.",
                    code="APPOINTMENT_SLOT_UNAVAILABLE",
                ) from exc
            if "uq_appointments_patient_client_op" in err_msg:
                # Race between distinct Idempotency-Keys carrying identical client_operation_id.
                existing = await self._appointments.get_by_patient_and_operation(
                    session,
                    patient_id=patient.id,
                    client_operation_id=payload.client_operation_id,
                )
                if existing is not None and existing.operation_request_hash == req_hash:
                    return IdempotentExecutionResult(
                        status_code=201,
                        body=jsonable_encoder(AppointmentOut.model_validate(existing)),
                        replayed=True,
                    )
                raise ConflictError(
                    message=(
                        "client_operation_id was already used with a different request payload."
                    ),
                    code="CLIENT_OPERATION_ID_CONFLICT",
                ) from exc
            DB_TRANSACTION_FAILURES_TOTAL.labels(
                operation="create_appointment", instance_id=settings.instance_id
            ).inc()
            raise ConflictError(
                message="Appointment could not be created due to a conflict.",
                code="APPOINTMENT_CONFLICT",
            ) from exc
        except DBAPIError:
            await session.rollback()
            DB_TRANSACTION_FAILURES_TOTAL.labels(
                operation="create_appointment", instance_id=settings.instance_id
            ).inc()
            raise
        except Exception:
            await session.rollback()
            raise

    async def list_appointments(
        self,
        session: AsyncSession,
        *,
        actor: User,
        status: str | None = None,
        doctor_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Appointment], int]:
        """Patients see only their own appointments; staff/admin can list across patients."""
        patient_scope = actor.id if actor.role == UserRole.PATIENT.value else None
        return await self._appointments.list_appointments(
            session,
            patient_id=patient_scope,
            doctor_id=doctor_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    async def get_appointment(
        self,
        session: AsyncSession,
        *,
        actor: User,
        appointment_id: uuid.UUID,
    ) -> Appointment:
        appointment = await self._appointments.get_by_id(session, appointment_id)
        if appointment is None:
            raise NotFoundError(message="Appointment not found.", code="APPOINTMENT_NOT_FOUND")
        if actor.role == UserRole.PATIENT.value and appointment.patient_id != actor.id:
            raise ForbiddenError(message="You cannot access another patient's appointment.")
        return appointment

    async def cancel_appointment(
        self,
        session: AsyncSession,
        *,
        actor: User,
        appointment_id: uuid.UUID,
        idempotency_key: str | None,
        request_id: str,
        settings: Settings,
    ) -> IdempotentExecutionResult:
        """Inherently idempotent appointment cancellation with optional Idempotency-Key replay."""
        scope = f"POST:/api/v1/appointments/{appointment_id}/cancel"
        req_hash = canonical_request_hash(
            {"appointment_id": str(appointment_id), "action": "cancel"}
        )

        async def _cancel_transition() -> tuple[int, dict, uuid.UUID | None]:
            appointment = await self._appointments.get_by_id(
                session, appointment_id, for_update=True
            )
            if appointment is None:
                raise NotFoundError(message="Appointment not found.", code="APPOINTMENT_NOT_FOUND")
            if actor.role == UserRole.PATIENT.value and appointment.patient_id != actor.id:
                raise ForbiddenError(message="You cannot cancel another patient's appointment.")
            if appointment.status == AppointmentStatus.COMPLETED.value:
                raise ConflictError(
                    message="Completed appointments cannot be cancelled.",
                    code="APPOINTMENT_ALREADY_COMPLETED",
                )

            if appointment.status != AppointmentStatus.CANCELLED.value:
                appointment.status = AppointmentStatus.CANCELLED.value
                appointment.cancelled_at = utc_now()
                await session.flush()
                await session.refresh(appointment)
                await self._audit.record(
                    session,
                    user_id=actor.id,
                    action="appointment.cancelled",
                    resource_type="appointment",
                    resource_id=str(appointment.id),
                    request_id=request_id,
                    metadata={"status": appointment.status},
                )
            body = jsonable_encoder(AppointmentOut.model_validate(appointment))
            return 200, body, appointment.id

        try:
            if idempotency_key:
                result = await self._idempotency.execute(
                    session,
                    user_id=actor.id,
                    operation_scope=scope,
                    idempotency_key=idempotency_key,
                    request_hash=req_hash,
                    retention_hours=settings.idempotency_retention_hours,
                    instance_id=settings.instance_id,
                    action=_cancel_transition,
                )
            else:
                status_code, body, _ = await _cancel_transition()
                result = IdempotentExecutionResult(
                    status_code=status_code, body=body, replayed=False
                )
            await session.commit()
            return result
        except Exception:
            await session.rollback()
            raise
