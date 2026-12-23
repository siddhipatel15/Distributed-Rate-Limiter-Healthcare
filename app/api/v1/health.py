"""Health, readiness, and restricted Prometheus metrics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.config import Settings
from app.core.exceptions import ForbiddenError, NotFoundError, ServiceUnavailableError
from app.core.responses import success_response
from app.utils.ip_address import is_trusted_proxy, normalize_ip, parse_trusted_networks

router = APIRouter(tags=["System"])


@router.get(
    "/health",
    summary="Liveness probe",
    description="Lightweight process liveness check. Never exposes configuration or secrets.",
)
async def health(request: Request):
    return success_response(request, {"status": "ok"})


@router.get(
    "/ready",
    summary="Readiness probe",
    description="Checks required PostgreSQL and Redis dependencies.",
    responses={503: {"description": "One or more dependencies are unavailable."}},
)
async def ready(request: Request):
    db_ok = False
    redis_ok = False
    try:
        db_ok = await request.app.state.db_manager.ping()
    except Exception:
        db_ok = False

    try:
        redis_ok = await request.app.state.redis_manager.ping()
    except Exception:
        redis_ok = False

    payload = {
        "status": "ready" if (db_ok and redis_ok) else "not_ready",
        "dependencies": {
            "postgres": "ok" if db_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    }
    if not (db_ok and redis_ok):
        raise ServiceUnavailableError(
            message="One or more required dependencies are unavailable.",
            code="DEPENDENCY_UNAVAILABLE",
            retry_after=5,
        )
    return success_response(request, payload)


@router.get(
    "/metrics",
    summary="Prometheus metrics",
    description=(
        "Exports low-cardinality Prometheus metrics. Restricted to internal/allowed networks "
        "or requests presenting the configured `METRICS_AUTH_TOKEN` bearer token."
    ),
    include_in_schema=True,
)
async def metrics(request: Request):
    settings: Settings = request.app.state.settings
    if not settings.metrics_enabled:
        raise NotFoundError(message="Metrics endpoint is disabled.")

    authorized = False
    if settings.metrics_auth_token:
        auth_header = request.headers.get("authorization", "")
        if auth_header == f"Bearer {settings.metrics_auth_token}":
            authorized = True
    else:
        peer_ip = normalize_ip(request.client.host if request.client else None)
        allowed_nets = parse_trusted_networks(settings.metrics_allowed_ip_list)
        authorized = is_trusted_proxy(peer_ip, allowed_nets)

    if not authorized:
        raise ForbiddenError(message="Metrics access is restricted.")

    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
