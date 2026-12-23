# Security Architecture & Controls

> **Disclaimer**: This project uses **synthetic healthcare data only** and is designed as an internship engineering demonstration. It is **not** HIPAA- or DPDP-certified for real clinical patient records.

## Implemented Controls
1. **Password Hashing**: Argon2id (`time_cost=2, memory_cost=65536, parallelism=2`) executed in a worker thread via `asyncio.to_thread()`.
2. **JWT Security**: PyJWT with explicit algorithm allowlist (`HS256`/`HS384`/`HS512`), required claims (`sub`, `role`, `iat`, `exp`, `jti`), issuer/audience validation, and authoritative DB lookup on every request for `is_active` and `role`.
3. **Privilege Escalation Prevention**: `RegisterRequest` forbids extra fields and `AuthService.register_patient()` always assigns `role="patient"`.
4. **RBAC & Ownership**: Admin-only clinic/doctor creation; patients can only read/cancel their own appointments.
5. **Login Brute-Force Protection**: Atomic pre-verification sliding-window slot reservation per account and per IP (`login_attempts.lua`), dummy Argon2id verification on missing/inactive accounts for timing parity, generic HTTP `401` errors, temporary cooldown (never permanent lockouts), timestamp-bounded reset on success without clearing shared IP counters.
6. **Trusted Proxy Configuration**: Nginx overwrites client-supplied `X-Real-IP` and `X-Forwarded-For`; FastAPI inspects forwarding headers only when the TCP peer is within `TRUSTED_PROXY_IPS`, and normalizes IPv4-mapped IPv6 addresses.
7. **Redis Privacy & Hardening**: HMAC-SHA256 hashed account/IP keys; `maxmemory-policy noeviction`; bounded 2s connect/command timeouts.
8. **Parameterized Queries**: 100% SQLAlchemy 2.x ORM / parameterized statements (no raw string interpolation).
9. **Sensitive Data Redaction**: Logging formatter and audit repository recursively redact `authorization`, `password`, `token`, `idempotency_key`, `email`, and related keys.
10. **Container & Edge Hardening**: Non-root `appuser` in Dockerfile, `client_max_body_size 1m` and `server_tokens off` in Nginx, internal-only network for PostgreSQL/Redis/API containers, `/metrics` restricted by IP allowlist or `METRICS_AUTH_TOKEN`.

## Production Deployment Requirements (Outside Internship Scope)
- Terminate **TLS/HTTPS** at Nginx or a managed cloud load balancer.
- Supply `JWT_SECRET_KEY`, `HMAC_KEY`, and database passwords via a **secrets manager** (Vault, AWS Secrets Manager, GCP Secret Manager).
- Restrict Redis access with authentication/ACLs and TLS in multi-host deployments.
- Add automated key rotation and formal compliance/penetration testing before handling real patient data.
