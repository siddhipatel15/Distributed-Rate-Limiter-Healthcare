"""Password hashing (Argon2id), JWT management, and HMAC key derivation."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import uuid
from datetime import timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.utils.datetime import utc_now

_password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

# Precomputed dummy hash used for timing parity on nonexistent/inactive login accounts.
_DUMMY_HASH = _password_hasher.hash("dummy-password-for-timing-parity-only!")


def hash_password_sync(password: str) -> str:
    """Hash a plaintext password using Argon2id (CPU-bound)."""
    return _password_hasher.hash(password)


def verify_password_sync(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash (CPU-bound)."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


async def hash_password(password: str) -> str:
    """Run Argon2id password hashing off the asyncio event loop."""
    return await asyncio.to_thread(hash_password_sync, password)


async def verify_password(password: str, password_hash: str) -> bool:
    """Run Argon2id password verification off the asyncio event loop."""
    return await asyncio.to_thread(verify_password_sync, password, password_hash)


async def verify_dummy_password(password: str) -> None:
    """Execute a dummy Argon2id check to keep login timing consistent."""
    await asyncio.to_thread(verify_password_sync, password, _DUMMY_HASH)


def create_access_token(
    *,
    subject: str,
    role: str,
    settings: Settings,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return (token, expires_in_seconds)."""
    now = utc_now()
    ttl_minutes = expires_minutes or settings.access_token_expire_minutes
    exp = now + timedelta(minutes=ttl_minutes)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    if settings.jwt_issuer:
        payload["iss"] = settings.jwt_issuer
    if settings.jwt_audience:
        payload["aud"] = settings.jwt_audience

    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, ttl_minutes * 60


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Validate and decode a JWT access token using an explicit algorithm allowlist."""
    options = {
        "require": ["sub", "role", "iat", "exp", "jti"],
        "verify_signature": True,
        "verify_exp": True,
        "verify_iat": True,
        "verify_iss": bool(settings.jwt_issuer),
        "verify_aud": bool(settings.jwt_audience),
    }
    kwargs: dict[str, Any] = {
        "algorithms": [settings.jwt_algorithm],
        "options": options,
    }
    if settings.jwt_issuer:
        kwargs["issuer"] = settings.jwt_issuer
    if settings.jwt_audience:
        kwargs["audience"] = settings.jwt_audience

    try:
        payload = jwt.decode(token, settings.jwt_secret_key, **kwargs)
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError(message="Authentication token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError(message="Invalid authentication token.") from exc

    return payload


def hmac_digest(value: str, key: str, *, length: int = 32) -> str:
    """Compute a keyed HMAC-SHA256 hex digest for sensitive Redis identifiers."""
    digest = hmac.new(key.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).hexdigest()
    return digest[:length]
