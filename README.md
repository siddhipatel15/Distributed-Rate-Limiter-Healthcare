# Distributed Rate Limiter — Healthcare

A production-style distributed backend API for a synthetic multi-specialty clinic chain in Ahmedabad, India. Built for **Stage 3 — System Design & Performance**, protecting clinic, doctor, authentication, and appointment APIs across multiple FastAPI instances behind Nginx using **Redis atomic Lua scripts** and **PostgreSQL durable idempotency**.

> **Data Notice**: Uses **synthetic healthcare data only**. No real patient medical records are stored or logged. Not HIPAA- or DPDP-certified for clinical production use.

---

## Key Features
- **Distributed Token Bucket (Redis + Lua)**: Single atomic `EVALSHA` call evaluating IP, user, route, and composite policies with fractional refill, Redis server time (`TIME`), backward clock safety, `NOSCRIPT` reload recovery, and zero partial token deduction on rejection.
- **Login Brute-Force Protection**: Atomic pre-verification sliding-window attempt reservation (`login_attempts.lua`) for account + IP limits plus temporary failed-login cooldowns, Argon2id timing parity, and generic `401` responses.
- **Retry-Safe & Durable Idempotency**: `Idempotency-Key` header backed by PostgreSQL `INSERT ... ON CONFLICT DO NOTHING` inside the business transaction, `Idempotency-Replayed: true` header, permanent `(patient_id, client_operation_id)` uniqueness, and `btree_gist` exclusion constraint preventing overlapping doctor appointments.
- **Resilient Poor-Connectivity Client**: `scripts/retry_client.py` with full-jitter exponential backoff, `Retry-After` compliance, and persistent operation IDs.
- **Multi-Instance Ready**: Nginx load balancer routing across stateless `api-1` and `api-2` sharing PostgreSQL and Redis on an internal Docker network.
- **Fail-Closed by Default**: Returns HTTP `503` (never `429`) when Redis is unreachable; optional explicit fail-open only for low-risk public reads (never auth or writes).
- **Observability**: Structured JSON logs with sensitive field redaction and restricted low-cardinality Prometheus `/metrics`.

---

## Architecture

```mermaid
flowchart LR
    Client["Patient / API Client"] --> Nginx["Nginx LB (:8080)"]
    Nginx --> API1["FastAPI api-1"]
    Nginx --> API2["FastAPI api-2"]
    API1 --> Redis[("Redis 7\nAtomic Lua")]
    API2 --> Redis
    API1 --> PG[("PostgreSQL 16\nACID + GiST")]
    API2 --> PG
```

See full diagrams in [`docs/diagrams/`](docs/diagrams/) and complete design in [`docs/DESIGN.md`](docs/DESIGN.md).

---

## Quick Start (Docker Compose)

### Windows (PowerShell)
```powershell
Copy-Item .env.example .env
# Edit .env with strong random JWT_SECRET_KEY and HMAC_KEY values
docker compose up -d --build
docker compose exec api-1 python scripts/seed_data.py
```

### Linux / macOS
```bash
cp .env.example .env
# Edit .env with strong random JWT_SECRET_KEY and HMAC_KEY values
docker compose up -d --build
docker compose exec api-1 python scripts/seed_data.py
```

Access:
- API Base: `http://localhost:8080/api/v1`
- Swagger UI: `http://localhost:8080/docs`
- OpenAPI JSON: `http://localhost:8080/openapi.json`
- Health / Readiness: `http://localhost:8080/health` | `http://localhost:8080/ready`

### Shutdown (Preserving Data)
```bash
docker compose down
```
*(Destructive cleanup removing DB/Redis volumes: `docker compose down -v` — only use intentionally.)*

---

## Database Migrations & Seeding
Migrations run automatically via the dedicated `migrate` service before `api-1` and `api-2` boot. To run manually:
```bash
docker compose run --rm migrate
docker compose exec api-1 python scripts/seed_data.py
```

---

## Example API Requests

```powershell
# Register a synthetic patient
Invoke-RestMethod -Method Post http://localhost:8080/api/v1/auth/register `
  -ContentType "application/json" `
  -Body '{"full_name":"Neha Shah","email":"neha.shah@example.com","password":"StrongPassword!2027"}'

# Login and retrieve JWT
$login = Invoke-RestMethod -Method Post http://localhost:8080/api/v1/auth/login `
  -ContentType "application/json" `
  -Body '{"email":"neha.shah@example.com","password":"StrongPassword!2027"}'
$token = $login.data.access_token

# Browse doctors (observe X-RateLimit-* and X-Instance-ID headers)
Invoke-WebRequest http://localhost:8080/api/v1/doctors | Select-Object -ExpandProperty Headers
```

---

## Testing & Performance Benchmarks

```bash
# Automated tests (requires running PostgreSQL + Redis test instances)
pytest --cov=app --cov-report=term-missing --cov-report=html:htmlcov --junitxml=junit.xml

# Linting & formatting
ruff check app tests scripts load_tests
ruff format --check app tests scripts load_tests

# Burst & retry tests against Docker Compose stack
python load_tests/burst_test.py --url http://localhost:8080/api/v1/doctors --bursts 100,500,1000 --capacity 60 --refill-rate 1.0
python load_tests/retry_test.py --email aarav.patel@example.com --password DemoPatient!2027 --retries 8
```

> **Verified Results**: All checks executed live on Docker Compose (`postgres:16-alpine`, `redis:7.4-alpine`, `nginx:1.27-alpine`, `api-1`, `api-2`):
> - **Ruff lint & format**: `0` errors across `100` files.
> - **Pytest suite**: **`45/45 passed`** in `36.55s` (`83.0%` overall coverage; `100%` on `security.py` & `policies.py`, `97.6%` on `token_bucket.py`, `96.8%` on `key_builder.py`, `94.1%` on `hashing.py`). Reports: [`reports/junit.xml`](reports/junit.xml), [`reports/htmlcov/index.html`](reports/htmlcov/index.html).
> - **Concurrent burst tests** (`DOCTORS_BUCKET_CAPACITY=60`, `1.0/s`): `100` → `60`×`200` / `40`×`429` (`50/50` split), `500` → `61`×`200` / `439`×`429` (`251/249`), `1,000` → `63`×`200` / `937`×`429` (`500/500`), **all `within_bound: true` with `0` errors**.
> - **Retry idempotency**: `8` concurrent identical bookings across `api-1`/`api-2` → `1` created + `7` `Idempotency-Replayed: true`, PostgreSQL `appointment_count = 1`.
> - **Login brute-force**: `8` concurrent invalid passwords → `5`×`401` + `3`×`429` (`Retry-After: 900`).
> - **Locust overload (`50` users, `20s`)**: `0` `5xx` errors, unthrottled `/health` median improved `14 ms → 6 ms` (`47 ms → 32 ms` P95). Full analysis & charts: [`docs/PERFORMANCE_REPORT.md`](docs/PERFORMANCE_REPORT.md).

---

## Documentation Links
- [System Design Document](docs/DESIGN.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Technical Trade-offs](docs/TRADE_OFFS.md)
- [Security Controls](docs/SECURITY.md)
- [API Reference](docs/API.md)
- [Retry Strategy & Idempotency](docs/RETRY_STRATEGY.md)
- [Testing & Demo Guide](docs/TESTING.md)
- [Performance Report](docs/PERFORMANCE_REPORT.md)
- [OpenAPI Spec](docs/openapi.json)
- [Internship Submission Document](docs/SUBMISSION.md)

---

## GitHub Repository Preparation
```bash
git init
git add .
git commit -m "Initial implementation of distributed healthcare rate limiter"
git branch -M main
git remote add origin https://github.com/siddhipatel15/Distributed-Rate-Limiter-Healthcare.git
git push -u origin main
```

**Suggested Description**: Distributed rate limiter for healthcare APIs using FastAPI, Redis, PostgreSQL, and atomic Lua scripts. Features per-user/IP/route limits, brute-force protection, durable idempotency, Docker, Pytest, and Locust benchmarks.

**Suggested Topics**: `python`, `fastapi`, `redis`, `postgresql`, `sqlalchemy`, `alembic`, `lua`, `rate-limiting`, `token-bucket`, `distributed-systems`, `api-security`, `jwt`, `idempotency`, `healthcare`, `nginx`, `docker`, `pytest`, `locust`, `performance-testing`, `internship-project`

---

## Author
*Internship Candidate — replace with your name and contact details.*
