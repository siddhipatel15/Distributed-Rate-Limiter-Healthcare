# Testing & 5–8 Minute Demonstration Guide

## Automated Test Suite
The test suite uses **Pytest**, **pytest-asyncio**, and **HTTPX** against **real PostgreSQL and Redis** instances:
- `tests/unit/` — settings validation, HMAC key builder, policy resolution, token bucket Lua edge cases (`NOSCRIPT`, malformed state, backward clock, no partial deduction), retry client.
- `tests/integration/` — auth/JWT lifecycle, per-user/IP/route limits, login brute-force protection, appointment overlap & idempotent cancel, durable idempotency replay/expiry, Redis fail-closed/open behavior, Alembic migration verification.
- `tests/concurrency/` — 100-request burst test, 2-instance shared limit test, concurrent login attempt race test, concurrent duplicate appointment retry test (verified against PostgreSQL row counts).
- `tests/security/` — RBAC & ownership, spoofed proxy headers, IPv4/IPv6 normalization, log redaction, low-cardinality metrics.

### Running Tests
```powershell
pytest --cov=app --cov-report=term-missing --cov-report=html:htmlcov --junitxml=junit.xml
```

## 5–8 Minute Live Demonstration Script
1. **Folder structure & design**: Show project tree and `docs/DESIGN.md` Mermaid diagrams.
2. **Start Docker Compose stack**: `docker compose up -d --build` and verify `docker compose ps` shows `postgres`, `redis`, `api-1`, `api-2`, `nginx` healthy.
3. **Seed synthetic data**: `docker compose exec api-1 python scripts/seed_data.py`.
4. **Open Swagger UI**: Visit `http://localhost:8080/docs`.
5. **Register & authenticate**: Register a synthetic patient via `POST /api/v1/auth/register` and obtain a JWT via `POST /api/v1/auth/login`.
6. **Normal requests**: Call `GET /api/v1/doctors` repeatedly; observe `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and alternating `X-Instance-ID` (`api-1` / `api-2`).
7. **Trigger HTTP 429**: Exceed configured policy; show JSON error envelope, `Retry-After`, and `Cache-Control: no-store`.
8. **Shared distributed limit**: Show the same JWT cannot bypass its limit across `api-1` and `api-2`.
9. **Login brute-force protection**: Send >5 invalid password attempts and show `429` with `Retry-After`.
10. **Idempotent appointment booking**: Call `POST /api/v1/appointments` with `Idempotency-Key` and `client_operation_id`; repeat the identical request and show `Idempotency-Replayed: true`.
11. **PostgreSQL verification**: Query `SELECT count(*) FROM appointments WHERE client_operation_id = '...';` → returns `1`.
12. **Burst & retry tests**: Run `python load_tests/burst_test.py` and `python load_tests/retry_test.py`.
13. **Automated tests & Locust reports**: Show Pytest output, coverage report, and `docs/PERFORMANCE_REPORT.md`.
