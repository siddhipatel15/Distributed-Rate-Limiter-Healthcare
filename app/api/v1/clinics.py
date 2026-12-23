"""Clinic API routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db, require_roles
from app.core.responses import success_response
from app.idempotency.hashing import validate_idempotency_key
from app.models.user import User, UserRole
from app.rate_limiter.dependencies import rate_limit_dependency
from app.schemas.clinic import ClinicCreate, ClinicOut
from app.schemas.common import ErrorEnvelope, SuccessEnvelope
from app.schemas.pagination import PaginatedData
from app.services.clinic_service import ClinicService

router = APIRouter(prefix="/clinics", tags=["Clinics"])

_RL_RESPONSES = {
    429: {
        "model": ErrorEnvelope,
        "description": "Rate limit exceeded (includes Retry-After header).",
    },
    503: {"model": ErrorEnvelope, "description": "Rate limiter unavailable."},
}


@router.get(
    "",
    summary="List clinics",
    description=(
        "Paginated public clinic listing filterable by city. "
        "Optional fail-open if explicitly configured."
    ),
    response_model=SuccessEnvelope[PaginatedData[ClinicOut]],
    responses=_RL_RESPONSES,
)
async def list_clinics(
    request: Request,
    response: Response,
    city: str | None = Query(default=None, max_length=80),
    is_active: bool | None = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=True),
):
    items, total = await ClinicService().list_clinics(
        db, city=city, is_active=is_active, limit=limit, offset=offset
    )
    data = PaginatedData[ClinicOut](
        items=[ClinicOut.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
    return success_response(request, data, headers=dict(response.headers))


@router.get(
    "/{clinic_id}",
    summary="Get clinic by ID",
    description="Uses normalized route template `/api/v1/clinics/{clinic_id}` for rate-limit keys.",
    response_model=SuccessEnvelope[ClinicOut],
    responses={404: {"model": ErrorEnvelope, "description": "Clinic not found."}, **_RL_RESPONSES},
)
async def get_clinic(
    request: Request,
    response: Response,
    clinic_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=True),
):
    clinic = await ClinicService().get_clinic(db, clinic_id)
    return success_response(
        request, ClinicOut.model_validate(clinic), headers=dict(response.headers)
    )


@router.post(
    "",
    status_code=201,
    summary="Create a clinic (Admin only)",
    description=(
        "Requires `admin` role and `Idempotency-Key` header for durable duplicate prevention."
    ),
    response_model=SuccessEnvelope[ClinicOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Unauthorized."},
        403: {"model": ErrorEnvelope, "description": "Admin role required."},
        409: {
            "model": ErrorEnvelope,
            "description": "Idempotency key reused with different payload.",
        },
        **_RL_RESPONSES,
    },
)
async def create_clinic(
    request: Request,
    response: Response,
    payload: ClinicCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    validated_key = validate_idempotency_key(idempotency_key)
    result = await ClinicService().create_clinic(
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
