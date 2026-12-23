"""Authentication API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user, get_db
from app.core.config import Settings
from app.core.responses import success_response
from app.models.user import User
from app.rate_limiter.dependencies import rate_limit_dependency
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.common import ErrorEnvelope, SuccessEnvelope
from app.schemas.user import UserOut
from app.services.auth_service import AuthService
from app.utils.ip_address import extract_client_ip, parse_trusted_networks

router = APIRouter(prefix="/auth", tags=["Authentication"])

_RATE_LIMIT_RESPONSES = {
    429: {
        "model": ErrorEnvelope,
        "description": "Rate limit or login brute-force protection triggered.",
        "headers": {
            "Retry-After": {
                "description": "Seconds to wait before retrying.",
                "schema": {"type": "integer"},
            },
            "X-RateLimit-Limit": {
                "description": "Binding bucket capacity.",
                "schema": {"type": "integer"},
            },
            "X-RateLimit-Remaining": {
                "description": "Remaining tokens.",
                "schema": {"type": "integer"},
            },
            "X-RateLimit-Reset": {
                "description": "Seconds until reset.",
                "schema": {"type": "integer"},
            },
        },
    },
    503: {
        "model": ErrorEnvelope,
        "description": "Rate-limiting/Redis dependency unavailable (fail-closed).",
    },
}


@router.post(
    "/register",
    status_code=201,
    summary="Register a patient account",
    description=(
        "Public registration always assigns the `patient` role. Extra role fields are rejected. "
        "Protected by IP, route, and IP-route token bucket policies."
    ),
    response_model=SuccessEnvelope[UserOut],
    responses={
        409: {"model": ErrorEnvelope, "description": "Email already registered."},
        **_RATE_LIMIT_RESPONSES,
    },
)
async def register(
    request: Request,
    response: Response,
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    service = AuthService()
    user = await service.register_patient(
        db,
        payload=payload,
        request_id=getattr(request.state, "request_id", "unknown"),
    )
    return success_response(
        request,
        UserOut.model_validate(user),
        status_code=201,
        headers=dict(response.headers),
    )


@router.post(
    "/login",
    summary="Authenticate and issue JWT access token",
    description=(
        "Protected by atomic pre-verification brute-force limiting (per-account and per-IP sliding "
        "windows plus temporary failed-login cooldown) and token bucket policies. Never fails open."
    ),
    response_model=SuccessEnvelope[TokenResponse],
    responses={
        401: {"model": ErrorEnvelope, "description": "Invalid credentials."},
        **_RATE_LIMIT_RESPONSES,
    },
)
async def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    settings: Settings = request.app.state.settings
    trusted_nets = parse_trusted_networks(settings.trusted_proxy_list)
    client_ip = extract_client_ip(request, trusted_nets)

    service = AuthService()
    token, expires_in, user = await service.login(
        db,
        payload=payload,
        client_ip=client_ip,
        request_id=getattr(request.state, "request_id", "unknown"),
        settings=settings,
        login_limiter=request.app.state.login_limiter,
    )
    data = TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user=UserOut.model_validate(user),
    )
    headers = {**dict(response.headers), "Cache-Control": "no-store"}
    return success_response(request, data, status_code=200, headers=headers)


@router.get(
    "/me",
    summary="Get authenticated user profile",
    description=(
        "Requires valid JWT Bearer token. Protected by IP, user, route, and user-route policies."
    ),
    response_model=SuccessEnvelope[UserOut],
    responses={
        401: {"model": ErrorEnvelope, "description": "Missing or invalid JWT."},
        **_RATE_LIMIT_RESPONSES,
    },
)
async def me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    _rl=rate_limit_dependency(is_low_risk_read=False),
):
    return success_response(
        request,
        UserOut.model_validate(current_user),
        headers=dict(response.headers),
    )
