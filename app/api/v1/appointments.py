"""Appointment booking, listing, detail, and cancellation routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.core.responses import success_response
from app.idempotency.hashing import validate_idempotency_key
from app.models.user import User
from app.rate_limiter.dependencies import rate_limit_dependency
from app.schemas.appointment import AppointmentCreate, AppointmentOut
from app.schemas.common import ErrorEnvelope, SuccessEnvelope
from app.schemas.pagination import PaginatedData
from app.services.appointment_service import AppointmentService

router = APIRouter(prefix="/appointments", tags=["Appointments"])

_WRITE_RESPONSES = {
    400: {
        "model": ErrorEnvelope,
        "description": "Missing/invalid Idempotency-Key or invalid booking request.",
    },
    401: {"model": ErrorEnvelope, "description": "Unauthorized."},
    409: {
        "model": ErrorEnvelope,
        "description": "Idempotency payload conflict or overlapping doctor slot.",
    },
    429: {
        "model": ErrorEnvelope,
        "description": "Appointment rate limit exceeded.",
        "headers": {
            "Retry-After": {
                "description": "Seconds to wait before retrying.",
                "schema": {"type": "integer"},
            },
        },
    },
    503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable (fail-closed)."},
}


@router.post(
    "",
    status_code=201,
    summary="Book an appointment (retry-safe & idempotent)",
    description=(
        "Requires JWT authentication, `Idempotency-Key` header, and stable `client_operation_id`. "
        "Replayed results return `Idempotency-Replayed: true`. Enforces strict appointment "
        "token bucket limits and PostgreSQL exclusion constraints preventing overlapping bookings."
    ),
    response_model=SuccessEnvelope[AppointmentOut],
    responses=_WRITE_RESPONSES,
)
async def create_appointment(
    request: Request,
    response: Response,
    payload: AppointmentCreate,
    idempotency_key: str | None = Header(
        default=None,
        alias="Idempotency-Key",
        description="Stable client-generated key (8-128 chars) for safe retries.",
    ),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    validated_key = validate_idempotency_key(idempotency_key)
    result = await AppointmentService().create_appointment(
        db,
        patient=current_user,
        payload=payload,
        idempotency_key=validated_key,
        request_id=getattr(request.state, "request_id", "unknown"),
        settings=request.app.state.settings,
    )
    headers = dict(response.headers)
    if result.replayed:
        headers["Idempotency-Replayed"] = "true"
    return success_response(request, result.body, status_code=result.status_code, headers=headers)


@router.get(
    "",
    summary="List appointments",
    description="Patients view only their own appointments; staff/admin can view across patients.",
    response_model=SuccessEnvelope[PaginatedData[AppointmentOut]],
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized."},
        429: {"model": ErrorEnvelope, "description": "Rate limit exceeded."},
        503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable."},
    },
)
async def list_appointments(
    request: Request,
    response: Response,
    status: str | None = Query(default=None, max_length=20),
    doctor_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    items, total = await AppointmentService().list_appointments(
        db,
        actor=current_user,
        status=status,
        doctor_id=doctor_id,
        limit=limit,
        offset=offset,
    )
    data = PaginatedData[AppointmentOut](
        items=[AppointmentOut.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
    return success_response(request, data, headers=dict(response.headers))


@router.get(
    "/{appointment_id}",
    summary="Get appointment by ID",
    description="Ownership enforced: patients can only view their own appointments.",
    response_model=SuccessEnvelope[AppointmentOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized."},
        403: {"model": ErrorEnvelope, "description": "Forbidden."},
        404: {"model": ErrorEnvelope, "description": "Not found."},
        429: {"model": ErrorEnvelope, "description": "Rate limit exceeded."},
        503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable."},
    },
)
async def get_appointment(
    request: Request,
    response: Response,
    appointment_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    appointment = await AppointmentService().get_appointment(
        db, actor=current_user, appointment_id=appointment_id
    )
    return success_response(
        request, AppointmentOut.model_validate(appointment), headers=dict(response.headers)
    )


@router.post(
    "/{appointment_id}/cancel",
    summary="Cancel an appointment (inherently idempotent)",
    description=(
        "Repeated cancellations succeed idempotently without duplicate audit events. "
        "Supports optional `Idempotency-Key` scoped to the target appointment ID."
    ),
    response_model=SuccessEnvelope[AppointmentOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized."},
        403: {"model": ErrorEnvelope, "description": "Forbidden."},
        404: {"model": ErrorEnvelope, "description": "Appointment not found."},
        409: {"model": ErrorEnvelope, "description": "Conflict (completed or key mismatch)."},
        429: {"model": ErrorEnvelope, "description": "Rate limit exceeded."},
        503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable."},
    },
)
async def cancel_appointment(
    request: Request,
    response: Response,
    appointment_id: uuid.UUID,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    validated_key = validate_idempotency_key(idempotency_key) if idempotency_key else None
    result = await AppointmentService().cancel_appointment(
        db,
        actor=current_user,
        appointment_id=appointment_id,
        idempotency_key=validated_key,
        request_id=getattr(request.state, "request_id", "unknown"),
        settings=request.app.state.settings,
    )
    headers = dict(response.headers)
    if result.replayed:
        headers["Idempotency-Replayed"] = "true"
    return success_response(request, result.body, status_code=result.status_code, headers=headers)
