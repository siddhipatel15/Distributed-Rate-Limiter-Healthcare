"""Route-aware FastAPI rate-limiting dependencies."""

from __future__ import annotations

import logging

from fastapi import Depends, Request, Response
from redis.exceptions import RedisError

from app.core.config import Settings
from app.core.exceptions import RateLimitExceededError, ServiceUnavailableError
from app.core.security import decode_access_token
from app.monitoring.metrics import RATE_LIMIT_DECISIONS_TOTAL, REDIS_ERRORS_TOTAL
from app.rate_limiter.decision import RateLimitDecision
from app.rate_limiter.policies import PolicyResolver
from app.rate_limiter.token_bucket import TokenBucketRateLimiter
from app.utils.ip_address import extract_client_ip, parse_trusted_networks

logger = logging.getLogger(__name__)


def get_normalized_route_id(request: Request) -> str:
    """Return normalized '<METHOD>:<route_template>' so IDs never explode Redis cardinality."""
    route = request.scope.get("route")
    template = getattr(route, "path", None) or request.url.path
    return f"{request.method.upper()}:{template}"


def _extract_verified_subject_optional(request: Request, settings: Settings) -> str | None:
    """Extract verified JWT subject if present; ignores invalid/missing tokens."""
    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.lower().startswith("bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    try:
        payload = decode_access_token(token, settings)
        sub = payload.get("sub")
        return str(sub) if sub else None
    except Exception:
        return None


def rate_limit_dependency(*, is_low_risk_read: bool = False):
    """Build a FastAPI dependency enforcing distributed token bucket policies.

    Never fails open for login or state-changing writes even if `RATE_LIMIT_FAILURE_MODE=open`.
    """

    async def _enforce(request: Request, response: Response) -> RateLimitDecision | None:
        settings: Settings = request.app.state.settings
        if not settings.rate_limit_enabled:
            return None

        route_id = get_normalized_route_id(request)
        trusted_nets = parse_trusted_networks(settings.trusted_proxy_list)
        client_ip = extract_client_ip(request, trusted_nets)

        # Use verified user injected by auth dependency if already resolved; otherwise check JWT.
        user_obj = getattr(request.state, "current_user", None)
        if user_obj is not None:
            user_id: str | None = str(user_obj.id)
        else:
            user_id = _extract_verified_subject_optional(request, settings)

        resolver: PolicyResolver = request.app.state.policy_resolver
        limiter: TokenBucketRateLimiter = request.app.state.token_bucket_limiter
        rules = resolver.build_rules(route_id=route_id, client_ip=client_ip, user_id=user_id)

        try:
            decision = await limiter.evaluate(rules, route_id=route_id)
        except RedisError as exc:
            allow_fail_open = (
                is_low_risk_read
                and settings.rate_limit_failure_mode == "open"
                and settings.fail_open_public_reads
            )
            if allow_fail_open:
                REDIS_ERRORS_TOTAL.labels(
                    operation="token_bucket",
                    failure_action="fail_open",
                    instance_id=settings.instance_id,
                ).inc()
                RATE_LIMIT_DECISIONS_TOTAL.labels(
                    outcome="fail_open",
                    policy="none",
                    route=route_id,
                    instance_id=settings.instance_id,
                ).inc()
                response.headers["X-RateLimit-Status"] = "fail-open"
                return None

            REDIS_ERRORS_TOTAL.labels(
                operation="token_bucket",
                failure_action="fail_closed",
                instance_id=settings.instance_id,
            ).inc()
            raise ServiceUnavailableError(
                message="Rate limiting service temporarily unavailable. Please retry shortly.",
                code="RATE_LIMITER_UNAVAILABLE",
                retry_after=5,
            ) from exc

        for header_name, header_val in decision.to_headers().items():
            response.headers[header_name] = header_val

        request.state.rate_limit_decision = decision.to_headers()
        request.state.rate_limit_policy = decision.binding_policy

        if not decision.allowed:
            raise RateLimitExceededError(
                retry_after=decision.retry_after,
                limit=decision.limit,
                remaining=decision.remaining,
                reset=decision.reset_seconds,
                message="Too many requests. Please try again later.",
            )

        return decision

    return Depends(_enforce)
