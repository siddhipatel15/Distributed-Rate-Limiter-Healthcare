"""Namespaced, privacy-preserving Redis key builder."""

from __future__ import annotations

from app.core.security import hmac_digest

RATE_LIMIT_PREFIX = "healthcare:rl:v1"
AUTH_PREFIX = "healthcare:auth:v1"


class RateLimitKeyBuilder:
    """Builds namespaced Redis keys using HMAC digests for sensitive identifiers."""

    def __init__(self, hmac_key: str) -> None:
        if not hmac_key:
            raise ValueError("hmac_key must be non-empty.")
        self._hmac_key = hmac_key

    def hash_ip(self, normalized_ip: str) -> str:
        return hmac_digest(f"ip:{normalized_ip}", self._hmac_key, length=32)

    def hash_account(self, normalized_email: str) -> str:
        return hmac_digest(f"account:{normalized_email.strip().lower()}", self._hmac_key, length=32)

    def user_key(self, user_id: str) -> str:
        return f"{RATE_LIMIT_PREFIX}:user:{user_id}"

    def ip_key(self, normalized_ip: str) -> str:
        return f"{RATE_LIMIT_PREFIX}:ip:{self.hash_ip(normalized_ip)}"

    def route_key(self, route_id: str) -> str:
        return f"{RATE_LIMIT_PREFIX}:route:{route_id}"

    def user_route_key(self, user_id: str, route_id: str) -> str:
        return f"{RATE_LIMIT_PREFIX}:user-route:{user_id}:{route_id}"

    def ip_route_key(self, normalized_ip: str, route_id: str) -> str:
        return f"{RATE_LIMIT_PREFIX}:ip-route:{self.hash_ip(normalized_ip)}:{route_id}"

    def login_account_key(self, normalized_email: str) -> str:
        return f"{AUTH_PREFIX}:account:{self.hash_account(normalized_email)}"

    def login_ip_key(self, normalized_ip: str) -> str:
        return f"{AUTH_PREFIX}:ip:{self.hash_ip(normalized_ip)}"

    def login_failure_key(self, normalized_email: str) -> str:
        return f"{AUTH_PREFIX}:fail:{self.hash_account(normalized_email)}"

    def login_cooldown_key(self, normalized_email: str) -> str:
        return f"{AUTH_PREFIX}:cooldown:{self.hash_account(normalized_email)}"
