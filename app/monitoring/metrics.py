"""Prometheus-compatible low-cardinality application metrics."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "healthcare_http_requests_total",
    "Total HTTP requests processed",
    ["method", "route", "status_code", "instance_id"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "healthcare_http_request_duration_seconds",
    "HTTP request processing duration in seconds",
    ["method", "route", "instance_id"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

RATE_LIMIT_DECISIONS_TOTAL = Counter(
    "healthcare_rate_limit_decisions_total",
    "Rate-limit decisions split by outcome and policy category",
    ["outcome", "policy", "route", "instance_id"],
)

RATE_LIMIT_DECISION_DURATION_SECONDS = Histogram(
    "healthcare_rate_limit_decision_duration_seconds",
    "Time spent evaluating distributed rate-limit policies via Redis Lua",
    ["instance_id"],
    buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.5),
)

LOGIN_THROTTLED_TOTAL = Counter(
    "healthcare_login_throttled_total",
    "Login attempts blocked by brute-force protection",
    ["scope", "instance_id"],
)

REDIS_ERRORS_TOTAL = Counter(
    "healthcare_redis_errors_total",
    "Redis errors encountered during rate-limiting or login checks",
    ["operation", "failure_action", "instance_id"],
)

IDEMPOTENCY_EVENTS_TOTAL = Counter(
    "healthcare_idempotency_events_total",
    "Idempotency replay, creation, and conflict events",
    ["event", "operation_scope", "instance_id"],
)

DB_TRANSACTION_FAILURES_TOTAL = Counter(
    "healthcare_db_transaction_failures_total",
    "Failed database transactions",
    ["operation", "instance_id"],
)

HTTP_5XX_ERRORS = Counter(
    "healthcare_http_5xx_errors_total",
    "Total HTTP 5xx responses",
    ["instance_id"],
)
