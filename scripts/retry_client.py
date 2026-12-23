"""Resilient retry client demonstrating poor-connectivity API consumption.

Features:
- Full-jitter exponential backoff
- Retry-After header compliance
- Stable Idempotency-Key & client_operation_id persistence before write dispatch
- Bounded retries only for transient network errors and HTTP 429/502/503/504
- Never retries permanent 4xx errors (400/401/403/404/409/422) or failed login credentials

Note: This is a demonstration client, not a full offline-first mobile application.
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})


def compute_backoff_delay(
    *,
    attempt: int,
    base_delay: float,
    max_delay: float,
    retry_after: float | None = None,
    rng: random.Random | None = None,
) -> float:
    """Compute full-jitter exponential backoff while honoring Retry-After as a lower bound."""
    generator = rng or random
    cap = min(max_delay, base_delay * (2**attempt))
    jittered = generator.uniform(0.0, cap)
    if retry_after is not None and retry_after > 0:
        return max(jittered, retry_after)
    return jittered


def parse_retry_after(header_value: str | None) -> float | None:
    """Parse integer/float Retry-After header value in seconds."""
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
        return parsed if parsed >= 0 else None
    except ValueError:
        return None


@dataclass(slots=True)
class RetryOutcome:
    response: httpx.Response | None
    attempts: int
    delays_applied: list[float]
    idempotency_key: str | None
    client_operation_id: str | None
    last_error: str | None = None


class OperationStateStore:
    """Persists operation identifiers before dispatch so interrupted writes retry safely."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> dict[str, str]:
        if not self._path.exists():
            return {}
        return json.loads(self._path.read_text(encoding="utf-8"))

    def get_or_create(self, logical_name: str) -> tuple[str, str]:
        data = self.load()
        idem_k = data.get(f"{logical_name}:idempotency_key")
        op_id = data.get(f"{logical_name}:client_operation_id")
        if not idem_k or not op_id:
            idem_k = f"idem-{uuid.uuid4()}"
            op_id = f"op-{uuid.uuid4()}"
            data[f"{logical_name}:idempotency_key"] = idem_k
            data[f"{logical_name}:client_operation_id"] = op_id
            self._path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return idem_k, op_id

    def clear(self, logical_name: str) -> None:
        if not self._path.exists():
            return
        data = self.load()
        data.pop(f"{logical_name}:idempotency_key", None)
        data.pop(f"{logical_name}:client_operation_id", None)
        self._path.write_text(json.dumps(data, indent=2), encoding="utf-8")


async def send_with_retries(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    max_attempts: int = 5,
    base_delay: float = 0.5,
    max_delay: float = 10.0,
    is_login: bool = False,
    idempotency_key: str | None = None,
    client_operation_id: str | None = None,
    rng: random.Random | None = None,
) -> RetryOutcome:
    """Execute an HTTP request with safe bounded retries for poor connectivity."""
    req_headers = dict(headers or {})
    if idempotency_key:
        req_headers["Idempotency-Key"] = idempotency_key

    payload = dict(json_body) if json_body is not None else None
    if payload is not None and client_operation_id and "client_operation_id" not in payload:
        payload["client_operation_id"] = client_operation_id

    delays: list[float] = []
    last_error: str | None = None
    last_response: httpx.Response | None = None

    for attempt in range(max_attempts):
        try:
            response = await client.request(method, url, headers=req_headers, json=payload)
            last_response = response
        except (
            httpx.TimeoutException,
            httpx.ConnectError,
            httpx.ReadError,
            httpx.NetworkError,
        ) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt + 1 >= max_attempts:
                return RetryOutcome(
                    response=None,
                    attempts=attempt + 1,
                    delays_applied=delays,
                    idempotency_key=idempotency_key,
                    client_operation_id=client_operation_id,
                    last_error=last_error,
                )
            delay = compute_backoff_delay(
                attempt=attempt, base_delay=base_delay, max_delay=max_delay, rng=rng
            )
            delays.append(delay)
            await asyncio.sleep(delay)
            continue

        # Never automatically retry invalid login credentials or non-transient 4xx errors.
        if is_login and response.status_code == 401:
            return RetryOutcome(
                response=response,
                attempts=attempt + 1,
                delays_applied=delays,
                idempotency_key=idempotency_key,
                client_operation_id=client_operation_id,
            )

        if response.status_code not in RETRYABLE_STATUS_CODES:
            return RetryOutcome(
                response=response,
                attempts=attempt + 1,
                delays_applied=delays,
                idempotency_key=idempotency_key,
                client_operation_id=client_operation_id,
            )

        if attempt + 1 >= max_attempts:
            return RetryOutcome(
                response=response,
                attempts=attempt + 1,
                delays_applied=delays,
                idempotency_key=idempotency_key,
                client_operation_id=client_operation_id,
            )

        retry_after = parse_retry_after(response.headers.get("Retry-After"))
        delay = compute_backoff_delay(
            attempt=attempt,
            base_delay=base_delay,
            max_delay=max_delay,
            retry_after=retry_after,
            rng=rng,
        )
        delays.append(delay)
        await asyncio.sleep(delay)

    return RetryOutcome(
        response=last_response,
        attempts=max_attempts,
        delays_applied=delays,
        idempotency_key=idempotency_key,
        client_operation_id=client_operation_id,
        last_error=last_error,
    )
