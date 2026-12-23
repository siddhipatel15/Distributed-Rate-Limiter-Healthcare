"""Unit tests for validated environment Settings."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_production_rejects_disabled_rate_limiting():
    with pytest.raises(ValidationError, match="RATE_LIMIT_ENABLED"):
        Settings(
            app_env="production",
            rate_limit_enabled=False,
            expose_instance_header=False,
            jwt_secret_key="a" * 40,
            hmac_key="b" * 40,
        )


def test_production_rejects_weak_or_default_secrets():
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            app_env="production",
            rate_limit_enabled=True,
            expose_instance_header=False,
            jwt_secret_key="replace-with-secure-random-secret-at-least-32-chars",
            hmac_key="b" * 40,
        )


def test_negative_capacity_and_refill_rejected():
    with pytest.raises(ValidationError):
        Settings(user_bucket_capacity=0)
    with pytest.raises(ValidationError):
        Settings(user_refill_tokens_per_second=-1.0)


def test_unsupported_jwt_algorithm_rejected():
    with pytest.raises(ValidationError, match="Unsupported JWT algorithm"):
        Settings(jwt_algorithm="none")


def test_invalid_retry_delay_bounds_rejected():
    with pytest.raises(ValidationError, match="RETRY_MAX_DELAY_SECONDS"):
        Settings(retry_base_delay_seconds=10.0, retry_max_delay_seconds=2.0)


def test_route_policy_overrides_json_validation():
    s = Settings(
        route_policy_overrides_json='{"GET:/api/v1/clinics":{"capacity":40,"refill_rate":2.0,"cost":2}}'
    )
    assert s.route_policy_overrides["GET:/api/v1/clinics"]["capacity"] == 40
    with pytest.raises(ValidationError, match="must be a positive number"):
        Settings(route_policy_overrides_json='{"GET:/api/v1/clinics":{"capacity":-5}}')
