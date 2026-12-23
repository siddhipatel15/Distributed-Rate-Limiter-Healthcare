"""Validated environment-based application settings using Pydantic Settings."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULTS = {
    "replace-with-secure-random-secret",
    "replace-with-secure-random-secret-at-least-32-chars",
    "replace-with-secure-hmac-key-at-least-32-chars",
    "changeme",
    "secret",
    "development",
    "dev-secret",
}

_ALLOWED_JWT_ALGORITHMS = {"HS256", "HS384", "HS512"}


class Settings(BaseSettings):
    """Application configuration loaded exclusively from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "Distributed Healthcare Rate Limiter"
    app_env: Literal["development", "test", "benchmark", "production"] = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    instance_id: str = "api-local"
    expose_instance_header: bool = True

    # Database & Redis
    database_url: str = Field(
        default="postgresql+asyncpg://healthcare:development_password@localhost:5432/healthcare"
    )
    redis_url: str = Field(default="redis://localhost:6379/0")
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=200)

    # Security & JWT
    jwt_secret_key: str = Field(default="replace-with-secure-random-secret-at-least-32-chars")
    jwt_algorithm: str = Field(default="HS256")
    jwt_issuer: str | None = Field(default="healthcare-rate-limiter")
    jwt_audience: str | None = Field(default="healthcare-api")
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    hmac_key: str = Field(default="replace-with-secure-hmac-key-at-least-32-chars")

    # Proxy & CORS
    trusted_proxy_ips: str = Field(default="127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16")
    cors_origins: str = Field(default="http://localhost:8080,http://127.0.0.1:8080")

    # Rate Limiting Core
    rate_limit_enabled: bool = True
    rate_limit_failure_mode: Literal["closed", "open"] = "closed"
    fail_open_public_reads: bool = False

    # Token Bucket Policies (capacity = burst allowance, refill = tokens/second)
    user_bucket_capacity: float = Field(default=100.0, gt=0)
    user_refill_tokens_per_second: float = Field(default=1.666667, gt=0)
    ip_bucket_capacity: float = Field(default=200.0, gt=0)
    ip_refill_tokens_per_second: float = Field(default=3.333333, gt=0)
    default_route_bucket_capacity: float = Field(default=500.0, gt=0)
    default_route_refill_tokens_per_second: float = Field(default=8.333333, gt=0)
    doctors_bucket_capacity: float = Field(default=60.0, gt=0)
    doctors_refill_tokens_per_second: float = Field(default=1.0, gt=0)
    appointment_bucket_capacity: float = Field(default=10.0, gt=0)
    appointment_refill_tokens_per_second: float = Field(default=0.166667, gt=0)
    auth_route_bucket_capacity: float = Field(default=60.0, gt=0)
    auth_route_refill_tokens_per_second: float = Field(default=1.0, gt=0)
    route_policy_overrides_json: str = Field(default="{}")

    # Login Brute-Force Protection
    login_account_max_attempts: int = Field(default=5, ge=1)
    login_ip_max_attempts: int = Field(default=20, ge=1)
    login_window_seconds: int = Field(default=900, ge=1)
    login_max_failed_attempts: int = Field(default=5, ge=1)
    login_cooldown_seconds: int = Field(default=900, ge=1)

    # Idempotency & Retry Defaults
    idempotency_retention_hours: int = Field(default=168, ge=1, le=8760)
    retry_max_attempts: int = Field(default=5, ge=0, le=20)
    retry_base_delay_seconds: float = Field(default=1.0, gt=0, le=60)
    retry_max_delay_seconds: float = Field(default=30.0, gt=0, le=300)

    # Redis Timeouts
    redis_connect_timeout_seconds: float = Field(default=2.0, gt=0, le=30)
    redis_command_timeout_seconds: float = Field(default=2.0, gt=0, le=30)

    # Logging & Metrics
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    metrics_enabled: bool = True
    metrics_auth_token: str | None = None
    metrics_allowed_ips: str = Field(
        default="127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"
    )

    # Optional seed credentials
    seed_admin_email: str = "admin@ahmedabadclinics.example"
    seed_admin_password: str | None = None
    seed_patient_email: str = "aarav.patel@example.com"
    seed_patient_password: str | None = None

    @field_validator("jwt_algorithm")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        algo = value.upper().strip()
        if algo not in _ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT algorithm '{value}'. Allowed: {sorted(_ALLOWED_JWT_ALGORITHMS)}"
            )
        return algo

    @field_validator("route_policy_overrides_json")
    @classmethod
    def validate_route_policy_overrides(cls, value: str) -> str:
        raw = value.strip() or "{}"
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"ROUTE_POLICY_OVERRIDES_JSON is not valid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("ROUTE_POLICY_OVERRIDES_JSON must be a JSON object.")
        for route_id, cfg in parsed.items():
            if not isinstance(route_id, str) or not isinstance(cfg, dict):
                raise ValueError("Each route override must map route_id string to a policy object.")
            for key in ("capacity", "refill_rate"):
                if key in cfg and (not isinstance(cfg[key], int | float) or cfg[key] <= 0):
                    raise ValueError(
                        f"Route override '{route_id}.{key}' must be a positive number."
                    )
            if "cost" in cfg and (not isinstance(cfg["cost"], int | float) or cfg["cost"] <= 0):
                raise ValueError(f"Route override '{route_id}.cost' must be a positive number.")
        return raw

    @model_validator(mode="after")
    def validate_security_and_retry_constraints(self) -> Settings:
        if self.retry_max_delay_seconds < self.retry_base_delay_seconds:
            raise ValueError("RETRY_MAX_DELAY_SECONDS must be >= RETRY_BASE_DELAY_SECONDS.")

        if self.app_env == "production":
            if not self.rate_limit_enabled:
                raise ValueError("RATE_LIMIT_ENABLED cannot be false in production.")
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false in production.")
            if self.expose_instance_header:
                raise ValueError("EXPOSE_INSTANCE_HEADER must be false in production.")
            if len(self.jwt_secret_key) < 32 or self.jwt_secret_key.lower() in _INSECURE_DEFAULTS:
                raise ValueError(
                    "JWT_SECRET_KEY must be a strong random secret (>= 32 chars) in production."
                )
            if len(self.hmac_key) < 32 or self.hmac_key.lower() in _INSECURE_DEFAULTS:
                raise ValueError(
                    "HMAC_KEY must be a strong random secret (>= 32 chars) in production."
                )
        else:
            if len(self.jwt_secret_key) < 16:
                raise ValueError("JWT_SECRET_KEY must be at least 16 characters.")
            if len(self.hmac_key) < 16:
                raise ValueError("HMAC_KEY must be at least 16 characters.")

        if self.rate_limit_failure_mode == "open" and not self.fail_open_public_reads:
            # Ensure fail-open only applies deliberately to low-risk public reads.
            self.fail_open_public_reads = True

        return self

    @property
    def trusted_proxy_list(self) -> list[str]:
        return [item.strip() for item in self.trusted_proxy_ips.split(",") if item.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def metrics_allowed_ip_list(self) -> list[str]:
        return [item.strip() for item in self.metrics_allowed_ips.split(",") if item.strip()]

    @property
    def route_policy_overrides(self) -> dict[str, dict[str, float]]:
        return json.loads(self.route_policy_overrides_json or "{}")


@lru_cache
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return Settings()
