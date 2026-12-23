"""Shared FastAPI dependencies for DB sessions, JWT auth, and RBAC."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False, description="JWT Bearer access token")


async def get_db(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session from the app's DatabaseManager."""
    async for session in request.app.state.db_manager.get_session():
        yield session


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Verify JWT signature/claims and load authoritative active user from PostgreSQL."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError(message="Bearer authentication token is required.")

    settings: Settings = request.app.state.settings
    payload = decode_access_token(credentials.credentials, settings)

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise UnauthorizedError(message="Invalid authentication token subject.") from exc

    user = await UserRepository().get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError(message="Authentication token is no longer valid.")

    # Inject verified user onto request.state so downstream rate-limiter keys use verified sub.
    request.state.current_user = user
    return user


def require_roles(*allowed_roles: UserRole):
    """Dependency enforcing RBAC using authoritative DB user role."""
    allowed_values = {role.value for role in allowed_roles}

    async def _check(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_values:
            raise ForbiddenError(message="Insufficient permissions for this operation.")
        return current_user

    return _check
