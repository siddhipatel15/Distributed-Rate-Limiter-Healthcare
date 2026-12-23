"""Canonical JSON request fingerprinting and idempotency key validation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.core.exceptions import BadRequestError

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def validate_idempotency_key(raw_key: str | None) -> str:
    """Validate required `Idempotency-Key` header format."""
    if not raw_key:
        raise BadRequestError(
            message="Idempotency-Key header is required for this operation.",
            code="IDEMPOTENCY_KEY_REQUIRED",
        )
    key = raw_key.strip()
    if not _KEY_PATTERN.match(key):
        raise BadRequestError(
            message=("Idempotency-Key must be 8-128 characters matching [A-Za-z0-9._:-]."),
            code="INVALID_IDEMPOTENCY_KEY",
        )
    return key


def canonical_request_hash(payload: dict[str, Any]) -> str:
    """Produce a deterministic SHA-256 hash of a normalized JSON payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
