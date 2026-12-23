"""Common API response envelope schemas for OpenAPI documentation."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    code: str = Field(..., examples=["RATE_LIMIT_EXCEEDED"])
    message: str = Field(..., examples=["Too many requests. Please try again later."])
    retry_after: int | None = Field(default=None, examples=[30])
    details: Any | None = None


class ErrorEnvelope(BaseModel):
    success: bool = False
    error: ErrorDetail
    request_id: str


class SuccessEnvelope(BaseModel, Generic[T]):
    success: bool = True
    data: T
    request_id: str
