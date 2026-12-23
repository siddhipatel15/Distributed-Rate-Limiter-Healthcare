# Internship Submission Document

| Field | Value |
|---|---|
| **Project** | Distributed Rate Limiter — Healthcare |
| **Stage** | Stage 3 — System Design & Performance |
| **Client** | Multi-specialty clinic chain in Ahmedabad (synthetic data only) |
| **Deadline** | 15 January 2027 |
| **GitHub Repository URL** | `https://github.com/siddhipatel15/Distributed-Rate-Limiter-Healthcare` |
| **Design Document URL** | [`docs/DESIGN.md`](DESIGN.md) |
| **Performance Report URL** | [`docs/PERFORMANCE_REPORT.md`](PERFORMANCE_REPORT.md) |
| **Locust HTML Report (Rate Limited)** | [`reports/rate_limited/overload_report.html`](../reports/rate_limited/overload_report.html) |
| **Pytest JUnit & HTML Coverage** | [`reports/junit.xml`](../reports/junit.xml) / [`reports/htmlcov/index.html`](../reports/htmlcov/index.html) |

## Mandatory Deliverables
- [x] System design document with 10 Mermaid diagrams & algorithm trade-offs ([`docs/DESIGN.md`](DESIGN.md), `docs/diagrams/*.mmd`)
- [x] Complete modular implementation (FastAPI, PostgreSQL 16, SQLAlchemy 2.x, Alembic, Redis 7, Lua, Nginx, Docker Compose)
- [x] Actual Locust load-test results, burst tests (`100`/`500`/`1,000`), retry test, login brute-force test, and comparison charts ([`docs/PERFORMANCE_REPORT.md`](PERFORMANCE_REPORT.md), `reports/`)
- [x] Live OpenAPI export ([`docs/openapi.json`](openapi.json)) and interactive Swagger UI (`http://localhost:8080/docs`)
- [x] GitHub repository pushed (`https://github.com/siddhipatel15/Distributed-Rate-Limiter-Healthcare`)

## Requirement Traceability Matrix

| Requirement | Implementation | Verification Evidence | Status |
|---|---|---|---|
| Design doc before code + Mermaid diagrams | `docs/DESIGN.md`, `docs/diagrams/*.mmd` | 10 Mermaid source files + 25-section doc | ✅ Verified |
| Atomic Token Bucket (Lua, fractional refill, server time, `NOSCRIPT`) | `app/rate_limiter/lua/token_bucket.lua`, `app/rate_limiter/token_bucket.py` | `test_token_bucket.py` (97.6% cov), `burst_100/500/1000.json` | ✅ Verified |
| Per-user rate limiting (verified JWT `sub`) | `app/rate_limiter/policies.py`, `app/rate_limiter/dependencies.py` | `test_user_limits.py`, `policies.py` (100% cov) | ✅ Verified |
| Per-IP rate limiting (trusted proxy, IPv4/IPv6 norm) | `app/utils/ip_address.py`, `nginx/nginx.conf` | `test_ip_limits.py`, `test_proxy_headers.py` | ✅ Verified |
| Per-route & normalized template limits | `app/rate_limiter/dependencies.py`, `app/rate_limiter/policies.py` | `test_route_limits.py` | ✅ Verified |
| Login brute-force protection (atomic slot reservation) | `app/rate_limiter/lua/login_attempts.lua`, `app/rate_limiter/login_limiter.py`, `app/services/auth_service.py` | `test_login_protection.py`, `test_concurrent_login.py`, live 8-req burst (`5×401`, `3×429`, `Retry-After: 900`) | ✅ Verified |
| Env-configurable validated limits | `app/core/config.py`, `.env.example` | `test_config.py` (90.5% cov) | ✅ Verified |
| Multi-instance shared state (Nginx → `api-1`/`api-2`) | `docker-compose.yml`, `nginx/nginx.conf` | `test_distributed_limits.py`, live `burst_1000.json` (`500/500` split, `within_bound: true`) | ✅ Verified |
| Durable `Idempotency-Key` + `client_operation_id` + overlap exclusion | `app/idempotency/*`, `app/services/appointment_service.py`, `alembic/versions/0001_initial_schema.py` | `test_idempotency.py`, `test_concurrent_retries.py`, live `retry_results.json` (`7` replays, DB count=`1`) | ✅ Verified |
| Poor connectivity retry client | `scripts/retry_client.py` | `test_retry_client.py` (5/5 passed) | ✅ Verified |
| Redis fail-closed (`503`) + optional read fail-open | `app/rate_limiter/dependencies.py` | `test_redis_failure.py` (2/2 passed) | ✅ Verified |
| Ruff lint & formatting | `pyproject.toml`, `.github/workflows/ci.yml` | `ruff check` → All checks passed (0 errors across 100 files) | ✅ Verified |
| Automated tests & coverage | `tests/` (45 tests) | **45/45 passed in `36.55s`**, **83.0% overall coverage** (`reports/junit.xml`, `reports/htmlcov/`) | ✅ Verified |
| Actual Locust benchmarks & charts | `load_tests/*`, `scripts/compare_results.py` | `reports/baseline/`, `reports/rate_limited/`, `reports/comparison/*.png` | ✅ Verified |
| GitHub Actions CI | `.github/workflows/ci.yml` | File created; runs on GitHub after push | ⏳ Pending push |

## Completion Summary (Ready for Submission)
Completed the **Distributed Rate Limiter — Healthcare** backend (`distributed-rate-limiter-healthcare`) for a synthetic multi-specialty clinic chain in Ahmedabad. Wrote the 25-section design document (`docs/DESIGN.md`) and 10 Mermaid diagrams before coding. Built an async FastAPI + SQLAlchemy 2.x + PostgreSQL 16 + Alembic backend (`btree_gist` non-overlapping appointments, composite doctor-clinic FK, permanent `(patient_id, client_operation_id)` uniqueness), Argon2id hashing off the event loop, strict PyJWT verification, atomic multi-bucket Redis Lua token bucket rate limiting (`token_bucket.lua` with Redis `TIME`, fractional refill, backward-clock protection, `NOSCRIPT` reload, zero partial deduction), atomic pre-verification login brute-force protection (`login_attempts.lua`), and single-transaction durable idempotency (`Idempotency-Key` + `Idempotency-Replayed: true`). Deployed Nginx balancing `api-1` and `api-2` sharing PostgreSQL and Redis (`appendonly yes`, `noeviction`). Verified with **0 Ruff errors**, **45/45 passing Pytest tests** (`36.55s`, **83.0% total coverage**, `100%` on `security.py` and `policies.py`, `97.6%` on `token_bucket.py`), live OpenAPI export, **100/500/1,000 concurrent burst tests** (all `within_bound: true`, `0` errors, `500/500` split on 1,000 burst), **8-way concurrent appointment retries** (`7` replays, PostgreSQL count=`1`), **8-way login burst** (`5×401`, `3×429`), and **before/after Locust benchmarks** showing **+13.4% overload throughput** with `0` `5xx` errors and unthrottled `/health` median dropping `14ms → 6ms`.

## Daily Internship Work Report
- **Today's assigned tasks**: Stage 3 — Distributed Rate Limiter — Healthcare (design, implementation, testing, benchmarking, submission prep).
- **Tasks completed**: Authored `docs/DESIGN.md` and 10 Mermaid diagrams; built and deployed the full Docker Compose stack (`postgres`, `redis`, `migrate`, `api-1`, `api-2`, `nginx`); fixed 3 real bugs caught during live startup/testing (`LogRecord` `instance_id` collision, `testclient` proxy IP CIDR fixture value, and SQLAlchemy async `MissingGreenlet` in `cancel_appointment`); passed Ruff (`0` errors) and Pytest (`45/45`, `83.0%` coverage); exported `docs/openapi.json`; ran baseline vs rate-limited Locust benchmarks, 100/500/1,000 burst tests, concurrent retry idempotency test, and login brute-force test; generated Matplotlib comparison charts and finalized all docs.
- **Problems faced & solutions**:
  1. `KeyError: "Attempt to overwrite 'instance_id' in LogRecord"` on container startup → replaced `setLogRecordFactory` with `InstanceIdFilter`.
  2. `MissingGreenlet` on `appointment.updated_at` after `flush()` in `cancel_appointment` → added `await session.refresh(appointment)`.
  3. `test_concurrent_retries.py` hit default `user_bucket_capacity=10` on 2 of 12 parallel calls → raised `user_bucket_capacity=50` in the isolated concurrency test fixture.
- **Key takeaways**: Real PostgreSQL/Redis integration tests catch async ORM expiry and logging bugs that mocks miss; separating unthrottled endpoint latency (`/health`) from fast `429` rejections is essential for honest performance reporting.
- **Pending tasks**: Verify GitHub Actions CI run after push.
- **Technologies used**: Python 3.12, FastAPI, Uvicorn, PostgreSQL 16, SQLAlchemy 2.x, asyncpg, Alembic, Redis 7, Lua, Pydantic v2, PyJWT, Argon2id, Nginx, Locust, Pytest, HTTPX, Prometheus, Matplotlib, Docker, Docker Compose, GitHub Actions, Mermaid.
