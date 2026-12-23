"""Structured JSON logging with sensitive data redaction."""

from __future__ import annotations

import logging
import sys
from typing import Any

from pythonjsonlogger.json import JsonFormatter

REDACTED_VALUE = "[REDACTED]"
SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "idempotency_key",
        "idempotency-key",
        "jwt",
        "secret",
        "email",
        "cookie",
        "set-cookie",
        "x-api-key",
    }
)


def redact_sensitive_data(data: Any) -> Any:
    """Recursively redact sensitive keys from dictionaries/lists before logging or auditing."""
    if isinstance(data, dict):
        sanitized: dict[str, Any] = {}
        for key, value in data.items():
            if str(key).lower() in SENSITIVE_KEYS:
                sanitized[key] = REDACTED_VALUE
            else:
                sanitized[key] = redact_sensitive_data(value)
        return sanitized
    if isinstance(data, list):
        return [redact_sensitive_data(item) for item in data]
    return data


class RedactingJsonFormatter(JsonFormatter):
    """JSON formatter that enforces redaction of sensitive log fields."""

    def add_fields(
        self,
        log_record: dict[str, Any],
        record: logging.LogRecord,
        message_dict: dict[str, Any],
    ) -> None:
        super().add_fields(log_record, record, message_dict)
        for key in list(log_record.keys()):
            if key.lower() in SENSITIVE_KEYS:
                log_record[key] = REDACTED_VALUE
            elif isinstance(log_record[key], dict | list):
                log_record[key] = redact_sensitive_data(log_record[key])


class InstanceIdFilter(logging.Filter):
    """Attach instance_id to log records without overwriting explicit values."""

    def __init__(self, instance_id: str) -> None:
        super().__init__()
        self._instance_id = instance_id

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "instance_id"):
            record.instance_id = self._instance_id
        return True


def configure_logging(level: str = "INFO", instance_id: str = "api-local") -> None:
    """Configure root structured JSON logging for the application."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)
    formatter = RedactingJsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
    )
    handler.setFormatter(formatter)
    handler.addFilter(InstanceIdFilter(instance_id))

    root.handlers.clear()
    root.addHandler(handler)
