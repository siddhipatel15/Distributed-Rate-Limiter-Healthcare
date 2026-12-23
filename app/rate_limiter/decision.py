"""Rate-limit decision and policy dataclasses."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class BucketRule:
    """Single Redis token bucket rule evaluated in a multi-policy Lua call."""

    policy_name: str  # low-cardinality label: user, ip, route, user-route, ip-route
    key: str
    capacity: float
    refill_rate: float
    cost: float = 1.0
    min_ttl_seconds: int = 0

    def __post_init__(self) -> None:
        if self.capacity <= 0:
            raise ValueError(f"Bucket capacity must be positive for {self.policy_name}.")
        if self.refill_rate <= 0:
            raise ValueError(f"Bucket refill_rate must be positive for {self.policy_name}.")
        if self.cost <= 0:
            raise ValueError(f"Bucket cost must be positive for {self.policy_name}.")


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """Result returned after atomic evaluation of all applicable buckets."""

    allowed: bool
    retry_after: int
    binding_policy: str
    limit: int
    remaining: int
    reset_seconds: int
    fail_open: bool = False

    def to_headers(self) -> dict[str, str]:
        """Convert decision metadata to documented HTTP response headers."""
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(0, self.remaining)),
            "X-RateLimit-Reset": str(max(0, self.reset_seconds)),
        }
        if not self.allowed:
            headers["Retry-After"] = str(max(1, self.retry_after))
            headers["Cache-Control"] = "no-store"
        if self.fail_open:
            headers["X-RateLimit-Status"] = "fail-open"
        return headers
