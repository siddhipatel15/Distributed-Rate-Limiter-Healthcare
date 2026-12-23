"""Unit tests for the resilient poor-connectivity retry client."""

from __future__ import annotations

import random

import httpx
import pytest
from scripts.retry_client import (
    OperationStateStore,
    compute_backoff_delay,
    parse_retry_after,
    send_with_retries,
)

pytestmark = pytest.mark.unit


def test_compute_backoff_respects_retry_after_and_cap():
    rng = random.Random(42)
    delay = compute_backoff_delay(
        attempt=0, base_delay=0.5, max_delay=10.0, retry_after=5.0, rng=rng
    )
    assert delay >= 5.0

    capped = compute_backoff_delay(
        attempt=20, base_delay=1.0, max_delay=3.0, retry_after=None, rng=rng
    )
    assert 0.0 <= capped <= 3.0


def test_parse_retry_after():
    assert parse_retry_after("12") == 12.0
    assert parse_retry_after("invalid") is None
    assert parse_retry_after(None) is None


def test_state_store_persists_stable_operation_ids(tmp_path):
    store = OperationStateStore(tmp_path / "state.json")
    k1, o1 = store.get_or_create("book-1")
    k2, o2 = store.get_or_create("book-1")
    assert (k1, o1) == (k2, o2)
    store.clear("book-1")
    k3, o3 = store.get_or_create("book-1")
    assert (k3, o3) != (k1, o1)


@pytest.mark.asyncio
async def test_retry_client_retries_429_and_reuses_idempotency_key():
    seen_keys: list[str | None] = []
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        seen_keys.append(request.headers.get("Idempotency-Key"))
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, json={"error": "rl"})
        if calls == 2:
            return httpx.Response(503, json={"error": "down"})
        return httpx.Response(201, json={"success": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        outcome = await send_with_retries(
            client,
            "POST",
            "http://test/api/v1/appointments",
            json_body={"slot": 1},
            base_delay=0.001,
            max_delay=0.01,
            idempotency_key="stable-key-1234",
            client_operation_id="stable-op-1234",
        )
    assert outcome.attempts == 3
    assert outcome.response is not None and outcome.response.status_code == 201
    assert seen_keys == ["stable-key-1234", "stable-key-1234", "stable-key-1234"]


@pytest.mark.asyncio
async def test_retry_client_does_not_retry_invalid_login_or_conflict():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401 if "login" in str(request.url) else 409)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        r_login = await send_with_retries(
            client, "POST", "http://test/api/v1/auth/login", is_login=True, base_delay=0.001
        )
        r_conflict = await send_with_retries(
            client, "POST", "http://test/api/v1/appointments", base_delay=0.001
        )
    assert r_login.attempts == 1
    assert r_conflict.attempts == 1
