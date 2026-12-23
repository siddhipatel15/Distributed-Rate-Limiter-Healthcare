"""Standardized JSON API response envelope builders."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


def get_request_id(request: Request) -> str:
    """Return the correlation request ID attached by middleware."""
    return getattr(request.state, "request_id", "unknown")


def success_response(
    request: Request,
    data: Any,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a standardized JSON success response."""
    payload = {
        "success": True,
        "data": jsonable_encoder(data),
        "request_id": get_request_id(request),
    }
    return JSONResponse(status_code=status_code, content=payload, headers=headers)


def error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    retry_after: int | None = None,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a standardized JSON error response without internal leakage."""
    error_body: dict[str, Any] = {
        "code": code,
        "message": message,
    }
    if retry_after is not None:
        error_body["retry_after"] = retry_after
    if details is not None:
        error_body["details"] = jsonable_encoder(details)

    payload = {
        "success": False,
        "error": error_body,
        "request_id": get_request_id(request),
    }
    return JSONResponse(status_code=status_code, content=payload, headers=headers)
