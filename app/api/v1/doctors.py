"""Doctor API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db, require_roles
from app.core.responses import success_response
from app.idempotency.hashing import validate_idempotency_key
from app.models.user import User, UserRole
from app.rate_limiter.dependencies import rate_limit_dependency
from app.schemas.common import ErrorEnvelope, SuccessEnvelope
from app.schemas.doctor import DoctorCreate, DoctorOut
from app.schemas.pagination import PaginatedData
from app.services.doctor_service import DoctorService

router = APIRouter(prefix="/doctors", tags=["Doctors"])

_RL_RESPONSES = {
    429: {
        "model": ErrorEnvelope,
        "description": "Rate limit exceeded (includes Retry-After header).",
    },
    503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable."},
}


@router.get(
    "",
    summary="List doctors",
    description=(
        "Paginated doctor listing with clinic/specialization filters. "
        "Enforces doctors route policy."
    ),
    response_model=SuccessEnvelope[PaginatedData[DoctorOut]],
    responses=_RL_RESPONSES,
)
async def list_doctors(
    request: Request,
    response: Response,
    clinic_id: uuid.UUID | None = Query(default=None),
    specialization: str | None = Query(default=None, max_length=100),
    is_available: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=True),
):
    items, total = await DoctorService().list_doctors(
        db,
        clinic_id=clinic_id,
        specialization=specialization,
        is_available=is_available,
        limit=limit,
        offset=offset,
    )
    data = PaginatedData[DoctorOut](
        items=[DoctorOut.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
    return success_response(request, data, headers=dict(response.headers))


@router.get(
    "/{doctor_id}",
    summary="Get doctor by ID",
    description=(
        "Uses normalized route template `/api/v1/doctors/{doctor_id}` "
        "so distinct IDs share one bucket."
    ),
    response_model=SuccessEnvelope[DoctorOut],
    responses={404: {"model": ErrorEnvelope, "description": "Doctor not found."}, **_RL_RESPONSES},
)
async def get_doctor(
    request: Request,
    response: Response,
    doctor_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=True),
):
    doctor = await DoctorService().get_doctor(db, doctor_id)
    return success_response(
        request, DoctorOut.model_validate(doctor), headers=dict(response.headers)
    )


@router.post(
    "",
    status_code=201,
    summary="Create a doctor (Admin only)",
    description=(
        "Requires `admin` role and `Idempotency-Key` header for durable duplicate prevention."
    ),
    response_model=SuccessEnvelope[DoctorOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized."},
        403: {"model": ErrorEnvelope, "description": "Admin role required."},
        409: {"model": ErrorEnvelope, "description": "Idempotency or record conflict."},
        **_RL_RESPONSES,
    },
)
async def create_doctor(
    request: Request,
    response: Response,
    payload: DoctorCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    validated_key = validate_idempotency_key(idempotency_key)
    result = await DoctorService().create_doctor(
        db,
        actor=admin_user,
        payload=payload,
        idempotency_key=validated_key,
        request_id=getattr(request.state, "request_id", "unknown"),
        settings=request.app.state.settings,
    )
    headers = dict(response.headers)
    if result.replayed:
        headers["Idempotency-Replayed"] = "true"
    return success_response(request, result.body, status_code=result.status_code, headers=headers)
