"""FastAPI application factory and lifespan management."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_v1_router
from app.api.v1.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.database import DatabaseManager
from app.core.exception_handlers import register_exception_handlers
from app.core.logging import configure_logging
from app.core.redis_client import RedisManager
from app.middleware.request_id import RequestIDMiddleware
from app.middleware.request_logging import RequestLoggingMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.rate_limiter.key_builder import RateLimitKeyBuilder
from app.rate_limiter.login_limiter import LoginBruteForceLimiter
from app.rate_limiter.policies import PolicyResolver
from app.rate_limiter.token_bucket import TokenBucketRateLimiter

logger = logging.getLogger(__name__)


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(level=settings.log_level, instance_id=settings.instance_id)

    db_manager = DatabaseManager(settings)
    redis_manager = RedisManager(settings)
    key_builder = RateLimitKeyBuilder(settings.hmac_key)
    policy_resolver = PolicyResolver(settings, key_builder)
    token_bucket_limiter = TokenBucketRateLimiter(redis_manager, settings.instance_id)
    login_limiter = LoginBruteForceLimiter(redis_manager, settings, key_builder)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info(
            "Starting application",
            extra={
                "env": settings.app_env,
                "instance_id": settings.instance_id,
                "rate_limit_enabled": settings.rate_limit_enabled,
                "failure_mode": settings.rate_limit_failure_mode,
            },
        )
        yield
        await redis_manager.close()
        await db_manager.dispose()
        logger.info("Application shutdown complete", extra={"instance_id": settings.instance_id})

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description=(
            "Distributed rate limiter for multi-specialty healthcare clinic APIs in Ahmedabad. "
            "Features atomic Redis Lua token bucket limiting (per-user, per-IP, per-route), "
            "login brute-force protection, and durable PostgreSQL idempotency."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.state.settings = settings
    app.state.instance_id = settings.instance_id
    app.state.db_manager = db_manager
    app.state.redis_manager = redis_manager
    app.state.key_builder = key_builder
    app.state.policy_resolver = policy_resolver
    app.state.token_bucket_limiter = token_bucket_limiter
    app.state.login_limiter = login_limiter

    # Middleware runs LIFO: RequestID wraps logging & security headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=[
            "X-Request-ID",
            "X-Instance-ID",
            "Retry-After",
            "X-RateLimit-Limit",
            "X-RateLimit-Remaining",
            "X-RateLimit-Reset",
            "Idempotency-Replayed",
        ],
    )
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIDMiddleware)

    register_exception_handlers(app)

    app.include_router(health_router)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
