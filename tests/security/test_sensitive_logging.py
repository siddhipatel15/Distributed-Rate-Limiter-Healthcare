"""Security tests ensuring sensitive fields are redacted and metrics stay low-cardinality."""

from __future__ import annotations

import pytest
from app.core.logging import REDACTED_VALUE, redact_sensitive_data
from prometheus_client import generate_latest

pytestmark = pytest.mark.security


def test_sensitive_keys_redacted_recursively():
    raw = {
        "method": "POST",
        "Authorization": "Bearer super-secret-jwt",
        "password": "MyPassword!123",
        "idempotency_key": "secret-key-xyz",
        "nested": {"email": "patient@example.com", "token": "abc", "status": "ok"},
    }
    cleaned = redact_sensitive_data(raw)
    assert cleaned["method"] == "POST"
    assert cleaned["Authorization"] == REDACTED_VALUE
    assert cleaned["password"] == REDACTED_VALUE
    assert cleaned["idempotency_key"] == REDACTED_VALUE
    assert cleaned["nested"]["email"] == REDACTED_VALUE
    assert cleaned["nested"]["token"] == REDACTED_VALUE
    assert cleaned["nested"]["status"] == "ok"


def test_metrics_do_not_contain_high_cardinality_pii_labels():
    output = generate_latest().decode("utf-8")
    for forbidden_label in ("user_id=", "email=", "ip=", "idempotency_key="):
        assert forbidden_label not in output
