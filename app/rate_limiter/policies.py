"""Configurable rate-limit policy resolution."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings
from app.rate_limiter.decision import BucketRule
from app.rate_limiter.key_builder import RateLimitKeyBuilder


@dataclass(frozen=True, slots=True)
class RoutePolicyConfig:
    capacity: float
    refill_rate: float
    cost: float = 1.0


class PolicyResolver:
    """Resolves the complete set of token bucket rules for a normalized route."""

    def __init__(self, settings: Settings, key_builder: RateLimitKeyBuilder) -> None:
        self._settings = settings
        self._keys = key_builder
        self._overrides = settings.route_policy_overrides

    def route_config(self, route_id: str) -> RoutePolicyConfig:
        """Return effective per-route config, honoring JSON env overrides first."""
        if route_id in self._overrides:
            ov = self._overrides[route_id]
            return RoutePolicyConfig(
                capacity=float(ov.get("capacity", self._settings.default_route_bucket_capacity)),
                refill_rate=float(
                    ov.get("refill_rate", self._settings.default_route_refill_tokens_per_second)
                ),
                cost=float(ov.get("cost", 1.0)),
            )

        if "/doctors" in route_id:
            return RoutePolicyConfig(
                capacity=self._settings.doctors_bucket_capacity,
                refill_rate=self._settings.doctors_refill_tokens_per_second,
            )
        if "/appointments" in route_id:
            return RoutePolicyConfig(
                capacity=self._settings.appointment_bucket_capacity,
                refill_rate=self._settings.appointment_refill_tokens_per_second,
            )
        if "/auth/" in route_id:
            return RoutePolicyConfig(
                capacity=self._settings.auth_route_bucket_capacity,
                refill_rate=self._settings.auth_route_refill_tokens_per_second,
            )
        return RoutePolicyConfig(
            capacity=self._settings.default_route_bucket_capacity,
            refill_rate=self._settings.default_route_refill_tokens_per_second,
        )

    def build_rules(
        self,
        *,
        route_id: str,
        client_ip: str,
        user_id: str | None,
    ) -> list[BucketRule]:
        """Construct all applicable bucket rules for a single request.

        Policies always include:
          - Global IP bucket
          - Global route bucket
        Plus:
          - Authenticated user bucket & user-route bucket (when JWT is verified)
          - IP-route bucket (for unauthenticated requests)
        """
        r_cfg = self.route_config(route_id)
        rules: list[BucketRule] = [
            BucketRule(
                policy_name="ip",
                key=self._keys.ip_key(client_ip),
                capacity=self._settings.ip_bucket_capacity,
                refill_rate=self._settings.ip_refill_tokens_per_second,
                cost=1.0,
            ),
            BucketRule(
                policy_name="route",
                key=self._keys.route_key(route_id),
                capacity=r_cfg.capacity,
                refill_rate=r_cfg.refill_rate,
                cost=r_cfg.cost,
            ),
        ]

        if user_id:
            rules.append(
                BucketRule(
                    policy_name="user",
                    key=self._keys.user_key(user_id),
                    capacity=self._settings.user_bucket_capacity,
                    refill_rate=self._settings.user_refill_tokens_per_second,
                    cost=1.0,
                )
            )
            # Per-user-per-route uses the route capacity/refill directly so one user
            # cannot exhaust another user's route quota or bypass the route policy.
            rules.append(
                BucketRule(
                    policy_name="user-route",
                    key=self._keys.user_route_key(user_id, route_id),
                    capacity=r_cfg.capacity,
                    refill_rate=r_cfg.refill_rate,
                    cost=r_cfg.cost,
                )
            )
        else:
            rules.append(
                BucketRule(
                    policy_name="ip-route",
                    key=self._keys.ip_route_key(client_ip, route_id),
                    capacity=r_cfg.capacity,
                    refill_rate=r_cfg.refill_rate,
                    cost=r_cfg.cost,
                )
            )

        return rules
