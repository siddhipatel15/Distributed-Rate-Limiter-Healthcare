"""Unit tests for rate-limit policy resolution."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from app.rate_limiter.decision import BucketRule
from app.rate_limiter.key_builder import RateLimitKeyBuilder
from app.rate_limiter.policies import PolicyResolver

pytestmark = pytest.mark.unit


def test_authenticated_request_includes_user_ip_route_user_route():
    settings = Settings(hmac_key="test-hmac-secret-at-least-32-chars")
    resolver = PolicyResolver(settings, RateLimitKeyBuilder(settings.hmac_key))
    rules = resolver.build_rules(
        route_id="POST:/api/v1/appointments",
        client_ip="198.51.100.5",
        user_id="user-1",
    )
    names = {r.policy_name for r in rules}
    assert names == {"ip", "route", "user", "user-route"}
    route_rule = next(r for r in rules if r.policy_name == "route")
    assert route_rule.capacity == settings.appointment_bucket_capacity


def test_anonymous_request_uses_ip_route_policy():
    settings = Settings(hmac_key="test-hmac-secret-at-least-32-chars")
    resolver = PolicyResolver(settings, RateLimitKeyBuilder(settings.hmac_key))
    rules = resolver.build_rules(
        route_id="GET:/api/v1/doctors/{doctor_id}",
        client_ip="198.51.100.5",
        user_id=None,
    )
    names = {r.policy_name for r in rules}
    assert names == {"ip", "route", "ip-route"}
    route_rule = next(r for r in rules if r.policy_name == "route")
    assert route_rule.capacity == settings.doctors_bucket_capacity


def test_route_override_takes_precedence():
    settings = Settings(
        hmac_key="test-hmac-secret-at-least-32-chars",
        route_policy_overrides_json='{"GET:/api/v1/clinics":{"capacity":7,"refill_rate":0.5,"cost":2}}',
    )
    resolver = PolicyResolver(settings, RateLimitKeyBuilder(settings.hmac_key))
    cfg = resolver.route_config("GET:/api/v1/clinics")
    assert (cfg.capacity, cfg.refill_rate, cfg.cost) == (7.0, 0.5, 2.0)


def test_bucket_rule_rejects_invalid_values():
    with pytest.raises(ValueError):
        BucketRule(policy_name="user", key="k", capacity=0, refill_rate=1.0)
    with pytest.raises(ValueError):
        BucketRule(policy_name="user", key="k", capacity=10, refill_rate=0)
    with pytest.raises(ValueError):
        BucketRule(policy_name="user", key="k", capacity=10, refill_rate=1.0, cost=0)
