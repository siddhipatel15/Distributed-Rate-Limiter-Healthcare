"""Authentication and patient registration service."""

from __future__ import annotations

from redis.exceptions import RedisError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    RateLimitExceededError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.security import (
    create_access_token,
    hash_password,
    verify_dummy_password,
    verify_password,
)
from app.models.user import User, UserRole
from app.rate_limiter.login_limiter import LoginBruteForceLimiter
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.audit_service import AuditService


class AuthService:
    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._users = user_repo or UserRepository()
        self._audit = audit_service or AuditService()

    async def register_patient(
        self,
        session: AsyncSession,
        *,
        payload: RegisterRequest,
        request_id: str,
    ) -> User:
        """Public registration always creates a `patient` account."""
        existing = await self._users.get_by_email(session, payload.email)
        if existing is not None:
            raise ConflictError(
                message="An account with this email already exists.",
                code="EMAIL_ALREADY_REGISTERED",
            )

        pw_hash = await hash_password(payload.password)
        try:
            user = await self._users.create(
                session,
                full_name=payload.full_name,
                email=payload.email,
                password_hash=pw_hash,
                role=UserRole.PATIENT.value,
            )
            await self._audit.record(
                session,
                user_id=user.id,
                action="user.registered",
                resource_type="user",
                resource_id=str(user.id),
                request_id=request_id,
                metadata={"role": user.role},
            )
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise ConflictError(
                message="An account with this email already exists.",
                code="EMAIL_ALREADY_REGISTERED",
            ) from exc
        await session.refresh(user)
        return user

    async def login(
        self,
        session: AsyncSession,
        *,
        payload: LoginRequest,
        client_ip: str,
        request_id: str,
        settings: Settings,
        login_limiter: LoginBruteForceLimiter,
    ) -> tuple[str, int, User]:
        """Authenticate user with atomic pre-verification brute-force protection."""
        server_now_ms = 0
        if settings.rate_limit_enabled:
            try:
                reservation = await login_limiter.reserve_attempt(
                    email=payload.email,
                    client_ip=client_ip,
                )
            except RedisError as exc:
                # Never fail open for authentication.
                raise ServiceUnavailableError(
                    message="Authentication protection service temporarily unavailable.",
                    code="AUTH_PROTECTION_UNAVAILABLE",
                    retry_after=5,
                ) from exc

            if not reservation.allowed:
                raise RateLimitExceededError(
                    retry_after=reservation.retry_after,
                    limit=(
                        settings.login_ip_max_attempts
                        if reservation.scope == "ip"
                        else settings.login_account_max_attempts
                    ),
                    remaining=0,
                    reset=reservation.retry_after,
                    message="Too many login attempts. Please try again later.",
                    code="LOGIN_RATE_LIMIT_EXCEEDED",
                )
            server_now_ms = reservation.server_now_ms

        user = await self._users.get_by_email(session, payload.email)
        if user is None or not user.is_active:
            # Constant-work timing parity so account existence is not disclosed.
            await verify_dummy_password(payload.password)
            if settings.rate_limit_enabled:
                await login_limiter.record_failure(email=payload.email)
            raise UnauthorizedError(
                message="Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )

        password_ok = await verify_password(payload.password, user.password_hash)
        if not password_ok:
            if settings.rate_limit_enabled:
                await login_limiter.record_failure(email=payload.email)
            await self._audit.record(
                session,
                user_id=user.id,
                action="auth.login_failed",
                resource_type="user",
                resource_id=str(user.id),
                request_id=request_id,
                metadata={"reason": "invalid_credentials"},
            )
            await session.commit()
            raise UnauthorizedError(
                message="Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )

        if settings.rate_limit_enabled:
            await login_limiter.record_success(
                email=payload.email,
                login_start_ms=server_now_ms,
            )

        token, expires_in = create_access_token(
            subject=str(user.id),
            role=user.role,
            settings=settings,
        )
        await self._audit.record(
            session,
            user_id=user.id,
            action="auth.login_succeeded",
            resource_type="user",
            resource_id=str(user.id),
            request_id=request_id,
            metadata={"role": user.role},
        )
        await session.commit()
        return token, expires_in, user
