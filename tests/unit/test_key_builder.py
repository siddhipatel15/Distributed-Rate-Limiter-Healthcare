"""Unit tests for HMAC-based Redis key builder."""

from __future__ import annotations

import pytest
from app.rate_limiter.key_builder import RateLimitKeyBuilder

pytestmark = pytest.mark.unit


def test_keys_are_namespaced_and_hide_raw_pii():
    kb = RateLimitKeyBuilder(hmac_key="unit-test-hmac-key-at-least-32-bytes")
    ip = "203.0.113.42"
    email = "Patient.Name@Example.COM"

    ip_key = kb.ip_key(ip)
    acct_key = kb.login_account_key(email)

    assert ip_key.startswith("healthcare:rl:v1:ip:")
    assert ip not in ip_key
    assert acct_key.startswith("healthcare:auth:v1:account:")
    assert "patient.name" not in acct_key.lower()
    assert "@" not in acct_key
    # Normalized case produces identical hash
    assert acct_key == kb.login_account_key("patient.name@example.com")


def test_different_hmac_keys_produce_different_digests():
    kb1 = RateLimitKeyBuilder(hmac_key="key-one-secret-value-at-least-16")
    kb2 = RateLimitKeyBuilder(hmac_key="key-two-secret-value-at-least-16")
    assert kb1.ip_key("198.51.100.1") != kb2.ip_key("198.51.100.1")


def test_route_and_user_key_format():
    kb = RateLimitKeyBuilder(hmac_key="unit-test-hmac-key-at-least-32-bytes")
    assert kb.user_key("u-123") == "healthcare:rl:v1:user:u-123"
    assert kb.route_key("GET:/api/v1/doctors/{doctor_id}") == (
        "healthcare:rl:v1:route:GET:/api/v1/doctors/{doctor_id}"
    )
    assert kb.user_route_key("u-123", "POST:/api/v1/appointments") == (
        "healthcare:rl:v1:user-route:u-123:POST:/api/v1/appointments"
    )
