# Architecture Overview

This document summarizes the runtime architecture of **Distributed Rate Limiter — Healthcare**; see [`DESIGN.md`](DESIGN.md) for the complete 25-section design specification.

## Request Path
1. **Patient / API Client** sends HTTPS/HTTP requests to `http://localhost:8080`.
2. **Nginx Reverse Proxy** terminates incoming requests, enforces `client_max_body_size 1m`, overwrites untrusted `X-Real-IP` and `X-Forwarded-For` headers, preserves `Authorization`, `Idempotency-Key`, and `X-Request-ID`, disables unsafe retries, and balances traffic across `api-1` and `api-2`.
3. **FastAPI Instances (`api-1`, `api-2`)** run identically with stateless workers:
   - Middleware attaches correlation ID, security headers, structured JSON logging, and low-cardinality Prometheus metrics.
   - Verified JWT authentication (`get_current_user`) resolves `request.state.current_user` from PostgreSQL before constructing user-scoped rate-limit keys.
   - `rate_limit_dependency` invokes `token_bucket.lua` via `EVALSHA` (with `NOSCRIPT` reload recovery) on the shared Redis instance.
   - Business services execute inside explicit PostgreSQL transactions coordinated by `IdempotencyService`.
4. **Redis 7 (Standalone, `appendonly yes`, `noeviction`)** executes atomic Lua scripts for both multi-policy token bucket rate limiting and login brute-force sliding windows.
5. **PostgreSQL 16 (`btree_gist`)** stores durable clinic/doctor/user records, appointments (with GiST overlap exclusion and `(patient_id, client_operation_id)` uniqueness), idempotency replay records, and redacted audit logs.

## Diagram Sources
- [`diagrams/architecture.mmd`](diagrams/architecture.mmd)
- [`diagrams/component_architecture.mmd`](diagrams/component_architecture.mmd)
- [`diagrams/database_erd.mmd`](diagrams/database_erd.mmd)
- [`diagrams/rate_limit_flow.mmd`](diagrams/rate_limit_flow.mmd)
- [`diagrams/token_bucket.mmd`](diagrams/token_bucket.mmd)
- [`diagrams/login_sequence.mmd`](diagrams/login_sequence.mmd)
- [`diagrams/appointment_sequence.mmd`](diagrams/appointment_sequence.mmd)
- [`diagrams/idempotency_sequence.mmd`](diagrams/idempotency_sequence.mmd)
- [`diagrams/redis_failure_flow.mmd`](diagrams/redis_failure_flow.mmd)
- [`diagrams/deployment.mmd`](diagrams/deployment.mmd)
