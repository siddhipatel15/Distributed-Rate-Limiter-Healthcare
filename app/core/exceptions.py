"""Centralized application exception hierarchy."""

from __future__ import annotations

from typing import Any


class AppException(Exception):
    """Base application error carrying safe client-facing metadata."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        retry_after: int | None = None,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retry_after = retry_after
        self.details = details
        self.headers = dict(headers or {})


class BadRequestError(AppException):
    def __init__(self, message: str = "Invalid request.", code: str = "BAD_REQUEST") -> None:
        super().__init__(status_code=400, code=code, message=message)


class UnauthorizedError(AppException):
    def __init__(
        self,
        message: str = "Authentication required.",
        code: str = "UNAUTHORIZED",
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"Cache-Control": "no-store", **(headers or {})}
        super().__init__(
            status_code=401,
            code=code,
            message=message,
            headers=merged_headers,
        )


class ForbiddenError(AppException):
    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        code: str = "FORBIDDEN",
    ) -> None:
        super().__init__(status_code=403, code=code, message=message)


class NotFoundError(AppException):
    def __init__(self, message: str = "Resource not found.", code: str = "NOT_FOUND") -> None:
        super().__init__(status_code=404, code=code, message=message)


class ConflictError(AppException):
    def __init__(self, message: str = "Resource conflict.", code: str = "CONFLICT") -> None:
        super().__init__(status_code=409, code=code, message=message)


class RateLimitExceededError(AppException):
    def __init__(
        self,
        *,
        retry_after: int,
        limit: int,
        remaining: int,
        reset: int,
        message: str = "Too many requests. Please try again later.",
        code: str = "RATE_LIMIT_EXCEEDED",
        headers: dict[str, str] | None = None,
    ) -> None:
        rl_headers = {
            "Retry-After": str(max(1, retry_after)),
            "X-RateLimit-Limit": str(limit),
            "X-RateLimit-Remaining": str(max(0, remaining)),
            "X-RateLimit-Reset": str(max(1, reset)),
            "Cache-Control": "no-store",
            **(headers or {}),
        }
        super().__init__(
            status_code=429,
            code=code,
            message=message,
            retry_after=max(1, retry_after),
            headers=rl_headers,
        )


class ServiceUnavailableError(AppException):
    def __init__(
        self,
        message: str = "Service temporarily unavailable. Please retry shortly.",
        code: str = "SERVICE_UNAVAILABLE",
        retry_after: int | None = None,
    ) -> None:
        headers = {"Cache-Control": "no-store"}
        if retry_after is not None:
            headers["Retry-After"] = str(max(1, retry_after))
        super().__init__(
            status_code=503,
            code=code,
            message=message,
            retry_after=retry_after,
            headers=headers,
        )
