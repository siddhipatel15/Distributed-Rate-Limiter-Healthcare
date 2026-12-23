"""Structured request logging and Prometheus HTTP metrics middleware."""

from __future__ import annotations

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.monitoring.metrics import HTTP_REQUEST_DURATION_SECONDS, HTTP_REQUESTS_TOTAL

logger = logging.getLogger("app.request")


def _normalized_route(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return str(path)
    return "unmatched"


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs non-sensitive request metadata and records low-cardinality Prometheus metrics."""

    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.perf_counter()
        response: Response = await call_next(request)
        duration_sec = time.perf_counter() - start
        duration_ms = round(duration_sec * 1000, 2)

        route_tpl = _normalized_route(request)
        instance_id = getattr(request.app.state, "instance_id", "unknown")

        HTTP_REQUESTS_TOTAL.labels(
            method=request.method,
            route=route_tpl,
            status_code=str(response.status_code),
            instance_id=instance_id,
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=request.method,
            route=route_tpl,
            instance_id=instance_id,
        ).observe(duration_sec)

        logger.info(
            "http_request",
            extra={
                "request_id": getattr(request.state, "request_id", "unknown"),
                "method": request.method,
                "route": route_tpl,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "instance_id": instance_id,
                "rate_limit_policy": getattr(request.state, "rate_limit_policy", None),
                "idempotency_replayed": response.headers.get("Idempotency-Replayed") == "true",
            },
        )
        return response
