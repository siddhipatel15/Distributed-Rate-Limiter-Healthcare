# System Design Document — Distributed Rate Limiter (Healthcare)

| Metadata | Value |
|---|---|
| **Project Name** | Distributed Rate Limiter — Healthcare |
| **Repository** | `distributed-rate-limiter-healthcare` |
| **Stage** | Stage 3 — System Design & Performance |
| **Client Context** | Multi-specialty clinic chain, Ahmedabad, India (synthetic data only) |
| **Status** | Phase 1 Initial Design (completed before application implementation) |
| **Target Submission** | 15 January 2027 |

> [!NOTE]
> This project uses **synthetic healthcare data only**. No real patient medical records or personally identifiable clinical information (PHI) are stored, processed, or logged. This system is an internship engineering demonstration and is not certified as HIPAA- or DPDP-compliant for production clinical use.

---

## 1. Project Overview

The **Distributed Rate Limiter — Healthcare** backend protects public and authenticated healthcare APIs operated by a multi-specialty clinic chain in Ahmedabad, India. Patients can browse clinic information, discover doctors, register accounts, authenticate with JWTs, and book or cancel appointments.

The system runs **multiple stateless FastAPI application instances** behind an **Nginx load balancer**, sharing a single **Redis** server for atomic distributed rate limiting and brute-force login protection, and a single **PostgreSQL** database for durable transactional business records and idempotency guarantees.

## 2. Problem Statement

Public-facing clinic APIs face four critical reliability and security challenges:

1. **Excessive traffic & abusive clients**: Unbounded requests from bots, misbehaving scripts, or noisy clients can exhaust worker threads and database connections, degrading service for legitimate patients.
2. **Multi-instance limit bypass**: In-memory per-process rate limiters allow clients to multiply their effective quota by the number of backend instances behind a load balancer.
3. **Credential brute-force attacks**: Attackers can launch concurrent password-guessing bursts against patient or staff accounts unless attempts are atomically throttled per account and per IP before password verification.
4. **Poor internet connectivity & duplicate writes**: Patients on unstable mobile networks frequently experience dropped responses and timeouts. Retrying `POST /api/v1/appointments` must never create duplicate bookings or double-book a doctor's time slot.

## 3. Project Objectives

- Enforce consistent **global rate limits** across multiple FastAPI instances (`api-1`, `api-2`) using atomic **Redis Lua** scripts.
- Implement a **Distributed Token Bucket** supporting controlled bursts, fractional refills, configurable costs, and Redis server time.
- Support independent, environment-configurable policies: **per-user**, **per-IP**, **per-route**, **per-user-per-route**, and **per-IP-per-route**.
- Provide atomic **login brute-force protection** combining account-based and IP-based attempt limits plus temporary failed-login cooldowns.
- Guarantee **retry-safe, duplicate-free writes** using PostgreSQL transactional idempotency (`Idempotency-Key` + durable `client_operation_id` + doctor overlap exclusion constraints).
- Fail **closed** (HTTP `503`) by default on Redis failures for login, writes, and protected endpoints, with optional explicit fail-open only for low-risk public reads.
- Measure and explain real **before-and-after performance** using Locust and deterministic concurrent HTTPX burst drivers.

## 4. Functional Requirements

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Patient self-registration (`POST /api/v1/auth/register`) always assigns `patient` role | Mandatory |
| FR-02 | JWT login (`POST /api/v1/auth/login`) with Argon2id hashing and `GET /api/v1/auth/me` | Mandatory |
| FR-03 | Clinic listing, detail view (public), and admin creation | Mandatory |
| FR-04 | Doctor listing with filters/pagination, detail view (public), and admin creation | Mandatory |
| FR-05 | Appointment booking (patient), listing (scoped by role), detail view (ownership checked), and idempotent cancellation | Mandatory |
| FR-06 | Atomic Token Bucket rate limiting across per-user, per-IP, per-route, and composite policies | Mandatory |
| FR-07 | All rate limits configurable via validated environment variables | Mandatory |
| FR-08 | Login brute-force protection (atomic slot reservation, failure tracking, temporary cooldown) | Mandatory |
| FR-09 | Durable `Idempotency-Key` replay with SHA-256 request fingerprinting and `Idempotency-Replayed: true` header | Mandatory |
| FR-10 | Long-term duplicate appointment prevention via `(patient_id, client_operation_id)` unique constraint | Mandatory |
| FR-11 | Overlapping appointment prevention for the same doctor via PostgreSQL exclusion constraint (`btree_gist`) | Mandatory |
| FR-12 | Health (`/health`), readiness (`/ready`), and restricted Prometheus `/metrics` endpoints | Mandatory |
| FR-13 | Resilient demo retry client (`scripts/retry_client.py`) with exponential backoff + full jitter + `Retry-After` support | Mandatory |

## 5. Non-Functional Requirements

- **Consistency**: Strict single-writer atomicity for rate-limit evaluation (Redis single-threaded Lua) and business commits (PostgreSQL ACID transactions).
- **Concurrency Safety**: Zero partial token deductions under simultaneous multi-policy evaluation; zero race-condition bypasses under 100–1,000 concurrent requests.
- **Security**: Argon2id hashing off the event loop, explicit JWT algorithm allowlist, HMAC-hashed Redis keys, trusted proxy IP extraction, generic auth errors, non-root containers, no secrets in code or logs.
- **Latency Overhead**: Low incremental rate-limit decision overhead (single Redis round-trip via `EVALSHA` for all applicable buckets).
- **Observability**: Structured JSON logs with request correlation IDs and low-cardinality Prometheus metrics.
- **Resilience**: Bounded Redis timeouts (2s connect / 2s command), graceful recovery after Redis outage, `noeviction` memory policy for active security state.
- **Maintainability**: Clean layered architecture (API → Dependencies → Services → Repositories → PostgreSQL/Redis), full Python type hints, Alembic migrations, Ruff linting.

## 6. Technology Stack and Justification

| Technology | Role | Justification |
|---|---|---|
| **Python 3.12** | Runtime | Modern typing, improved async performance, clean ecosystem support |
| **FastAPI + Uvicorn** | Async Web API & ASGI Server | Native OpenAPI/Swagger, dependency injection, high-concurrency async I/O |
| **PostgreSQL 16** | Primary Database | ACID transactions, `INSERT ... ON CONFLICT`, row locks, `btree_gist` exclusion constraints for non-overlapping appointments |
| **SQLAlchemy 2.x + asyncpg** | Async ORM & Driver | High-performance non-blocking DB access with strict parameterized queries |
| **Alembic** | Schema Migrations | Versioned, reproducible schema evolution executed via dedicated `migrate` container |
| **Redis 7 + redis-py (async)** | Distributed Limiter State | Sub-millisecond in-memory store, single-threaded atomic Lua scripting, server clock (`TIME`) |
| **Lua Scripting** | Atomic Coordination | Evaluates multiple rate-limit buckets in one round-trip with zero race conditions |
| **Pydantic v2 + Pydantic Settings** | Validation & Config | Fast schema validation and strict startup env validation |
| **PyJWT + Argon2-cffi** | Auth & Password Hashing | Standard JWT claims with allowlisted algorithms; memory-hard Argon2id hashing |
| **Nginx 1.27** | Reverse Proxy & LB | Round-robin balancing across `api-1`/`api-2`, overwrites untrusted forwarding headers, body size limits |
| **Locust + HTTPX** | Load & Burst Testing | Realistic sustained workloads plus deterministic concurrent burst/retry scripts |
| **Pytest + pytest-asyncio** | Automated Testing | Real Postgres/Redis integration, concurrency, and security test suites |
| **Prometheus Client** | Metrics | Industry-standard histograms and counters with low-cardinality labels |
| **Docker & Compose** | Packaging & Orchestration | Reproducible multi-instance deployment with internal networking |

## 7. High-Level System Architecture

```mermaid
flowchart LR
    Client["Patient / API Client\n(Poor / Normal Network)"]
    Nginx["Nginx Reverse Proxy\n& Load Balancer\n(:8080)"]
    API1["FastAPI Instance api-1\n(Uvicorn, Auth, RL, Services)"]
    API2["FastAPI Instance api-2\n(Uvicorn, Auth, RL, Services)"]
    Redis[("Redis 7 Standalone\nAtomic Lua Token Bucket\n& Login Attempt Counters\n(noeviction, AOF)")]
    PG[("PostgreSQL 16\nUsers, Clinics, Doctors,\nAppointments, Idempotency,\nAudit Logs")]
    Prom["Prometheus Scraper\n(Internal /metrics)"]

    Client -->|"HTTPS / HTTP\nAuthorization + Idempotency-Key"| Nginx
    Nginx -->|"Round-Robin\nTrusted Proxy Headers"| API1
    Nginx -->|"Round-Robin\nTrusted Proxy Headers"| API2
    API1 -->|"EVALSHA (Atomic Lua)"| Redis
    API2 -->|"EVALSHA (Atomic Lua)"| Redis
    API1 -->|"Async SQLAlchemy\nTransactions"| PG
    API2 -->|"Async SQLAlchemy\nTransactions"| PG
    Prom -.->|"Internal Network"| API1
    Prom -.->|"Internal Network"| API2
```

*Source: [`docs/diagrams/architecture.mmd`](diagrams/architecture.mmd)*

All traffic enters through Nginx on port `8080`. Backend API containers, PostgreSQL, and Redis live on an internal Docker network without direct host exposure by default. Nginx preserves `Authorization`, `Idempotency-Key`, and `X-Request-ID` headers, overwrites untrusted `X-Forwarded-For` / `X-Real-IP` headers, and disables automatic retrying of non-idempotent write requests.

## 8. Component-Level Architecture

```mermaid
flowchart TB
    subgraph API["FastAPI Application Layer (api-1 / api-2)"]
        MW["Middleware Stack\nRequestID -> SecurityHeaders -> RequestLogging"]
        Router["APIRouter (/api/v1)\nAuth | Clinics | Doctors | Appointments | Health"]
        AuthDep["Auth Dependencies\nJWT Verification + RBAC + Active User Check"]
        RLDep["Rate Limiter Dependencies\nPolicy Resolver + Key Builder + TokenBucket + LoginLimiter"]
        Idem["Idempotency Engine\nCanonical SHA-256 Hash + Conflict-Safe TX"]
        Services["Business Services\nAuthService | ClinicService | DoctorService | AppointmentService | AuditService"]
        Repos["Repositories\nAsync SQLAlchemy 2.x Queries"]
        Metrics["Monitoring\nPrometheus Metrics Collector"]
    end

    subgraph External["Shared Data Tier"]
        Redis[("Redis\ntoken_bucket.lua\nlogin_attempts.lua")]
        Postgres[("PostgreSQL\nACID Transactions\nExclusion & Unique Constraints")]
    end

    MW --> Router
    Router --> AuthDep
    Router --> RLDep
    AuthDep --> RLDep
    RLDep -->|"EVALSHA / NOSCRIPT recovery"| Redis
    RLDep --> Idem
    Idem --> Services
    Services --> Repos
    Repos --> Postgres
    Idem --> Postgres
    MW --> Metrics
    RLDep --> Metrics
    Idem --> Metrics
```

*Source: [`docs/diagrams/component_architecture.mmd`](diagrams/component_architecture.mmd)*

## 9. Database Design

```mermaid
erDiagram
    USERS {
        uuid id PK
        string full_name
        string email UK "normalized lowercase"
        string password_hash "Argon2id"
        string role "patient|doctor|receptionist|admin"
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    CLINICS {
        uuid id PK
        string name
        string address
        string city
        string contact_number
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    DOCTORS {
        uuid id PK
        uuid clinic_id FK
        uuid user_id FK "nullable"
        string full_name
        string specialization
        integer consultation_duration "minutes"
        boolean is_available
        timestamptz created_at
        timestamptz updated_at
    }

    APPOINTMENTS {
        uuid id PK
        uuid patient_id FK
        uuid doctor_id FK
        uuid clinic_id FK
        string client_operation_id "UK with patient_id"
        string operation_request_hash "SHA-256"
        timestamptz appointment_start
        timestamptz appointment_end
        string status "scheduled|confirmed|completed|cancelled"
        timestamptz created_at
        timestamptz updated_at
        timestamptz cancelled_at "nullable"
    }

    IDEMPOTENCY_RECORDS {
        uuid id PK
        uuid user_id FK
        string operation_scope "e.g. POST:/api/v1/appointments"
        string idempotency_key "UK with user_id, scope"
        string request_hash "SHA-256"
        integer response_status_code
        jsonb response_body "sanitized replay payload"
        uuid resource_id "nullable"
        timestamptz created_at
        timestamptz completed_at "nullable"
        timestamptz expires_at "indexed"
    }

    AUDIT_LOGS {
        uuid id PK
        uuid user_id FK "nullable"
        string action
        string resource_type
        string resource_id "nullable"
        string request_id
        jsonb metadata "redacted"
        timestamptz created_at "indexed"
    }

    CLINICS ||--o{ DOCTORS : "employs"
    USERS ||--o| DOCTORS : "optional profile"
    USERS ||--o{ APPOINTMENTS : "books as patient"
    DOCTORS ||--o{ APPOINTMENTS : "attends"
    CLINICS ||--o{ APPOINTMENTS : "hosts"
    USERS ||--o{ IDEMPOTENCY_RECORDS : "owns"
    USERS ||--o{ AUDIT_LOGS : "triggers"
```

*Source: [`docs/diagrams/database_erd.mmd`](diagrams/database_erd.mmd)*

### Key Database Constraints & Indexes
- **Users**: Unique constraint & index on normalized lowercase `email`; check constraint on `role` (`patient`, `doctor`, `receptionist`, `admin`).
- **Clinics**: Index on `city`.
- **Doctors**: Indexes on `clinic_id` and `specialization`; composite foreign key support (`(id, clinic_id)` unique) so appointments strictly enforce doctor-clinic consistency at the DB level; check constraint `consultation_duration > 0 AND consultation_duration <= 240`.
- **Appointments**:
  - Unique constraint `uq_appointments_patient_operation` on `(patient_id, client_operation_id)` for permanent duplicate prevention.
  - Composite FK `(doctor_id, clinic_id)` → `doctors(id, clinic_id)` guaranteeing clinic consistency.
  - Check constraint `appointment_end > appointment_start` and valid `status`.
  - **PostgreSQL `EXCLUDE USING gist`** constraint (`doctor_id WITH =, tstzrange(appointment_start, appointment_end, '[)') WITH &&`) `WHERE (status IN ('scheduled', 'confirmed'))` preventing overlapping active appointments even under concurrent inserts.
  - Indexes on `patient_id`, `doctor_id`, `status`, `appointment_start`, and composite `(doctor_id, appointment_start)`.
- **Idempotency Records**:
  - Unique constraint `uq_idempotency_user_scope_key` on `(user_id, operation_scope, idempotency_key)`.
  - Index on `expires_at` for scheduled cleanup jobs.
- **Audit Logs**: Index on `created_at` and `(resource_type, resource_id)`. No passwords, tokens, raw idempotency keys, or sensitive medical data are ever stored in `metadata`.

All schema changes are managed exclusively through **Alembic** migrations (never `Base.metadata.create_all` in production).

## 10. Redis Data Model

### Namespaced Key Schema

| Key Pattern | Purpose | Data Structure | TTL Strategy |
|---|---|---|---|
| `healthcare:rl:v1:user:{user_id}` | Authenticated per-user bucket | Hash (`tokens`, `last_refill`) | `ceil(capacity / rate * 2) + 60` s |
| `healthcare:rl:v1:ip:{ip_hash}` | Global per-IP bucket | Hash (`tokens`, `last_refill`) | `ceil(capacity / rate * 2) + 60` s |
| `healthcare:rl:v1:route:{route_id}` | Global per-route bucket | Hash (`tokens`, `last_refill`) | `ceil(capacity / rate * 2) + 60` s |
| `healthcare:rl:v1:user-route:{user_id}:{route_id}` | Per-user per-route bucket | Hash (`tokens`, `last_refill`) | `ceil(capacity / rate * 2) + 60` s |
| `healthcare:rl:v1:ip-route:{ip_hash}:{route_id}` | Per-IP per-route bucket | Hash (`tokens`, `last_refill`) | `ceil(capacity / rate * 2) + 60` s |
| `healthcare:auth:v1:account:{account_hash}` | Account total login attempts (sliding window) | ZSET (timestamp+nonce members) | `window_seconds + 60` s |
| `healthcare:auth:v1:ip:{ip_hash}` | IP total login attempts (sliding window) | ZSET (timestamp+nonce members) | `window_seconds + 60` s |
| `healthcare:auth:v1:fail:{account_hash}` | Account failed login events (sliding window) | ZSET (timestamp+nonce members) | `max(window_seconds, cooldown_seconds) + 60` s |
| `healthcare:auth:v1:cooldown:{account_hash}` | Temporary login cooldown flag | String (`"1"`) | `cooldown_seconds` |

- `ip_hash` and `account_hash` are computed with **HMAC-SHA256** using a dedicated server-side key derived from configuration so raw emails and IP addresses are never exposed in Redis keys.
- `route_id` uses the normalized HTTP method + FastAPI route template (e.g., `GET:/api/v1/doctors/{doctor_id}`), ensuring distinct resource IDs share one bounded key.
- Redis is configured with `maxmemory-policy noeviction` and `appendonly yes` (AOF) so active security counters are never silently evicted under memory pressure.

### Memory Estimation
Each token bucket hash consumes ~150–250 bytes (including Redis key overhead). At 100,000 active identities × ~3 buckets each (~300,000 keys), Redis memory usage is roughly 60–90 MB—comfortably within a small standalone instance.

## 11. Rate-Limiting Algorithm Selection

| Algorithm | Burst Support | Boundary Accuracy | Memory Usage | Complexity | Suitability for Healthcare API |
|---|---|---|---|---|---|
| **Fixed Window** | Poor (2x spike at boundary) | Low | Very Low | Low | Vulnerable to boundary bursts |
| **Sliding Window Log** | Strict | Exact | High (O(requests)) | Medium | Expensive memory for busy public routes; good for low-volume login tracking |
| **Sliding Window Counter** | Moderate | Approximate | Low | Medium | Reasonable, but less intuitive burst control than token bucket |
| **Token Bucket** *(Selected)* | **Controlled burst up to capacity** | **Exact continuous refill** | **Very Low (O(1) per key)** | **Medium (Lua)** | **Ideal: allows normal patient bursts (loading clinic + doctors) while bounding sustained load** |
| **Leaky Bucket** | No (smooths/queues) | Strict constant rate | Low–Medium | High (queueing) | Adds latency/queueing complexity unsuitable for synchronous REST APIs |

**Decision**:
- **Primary API Rate Limiter**: **Distributed Token Bucket** in Redis Lua. Patients opening the clinic app often issue several parallel reads (clinics, doctors, available slots) in a burst; Token Bucket allows controlled bursts up to `capacity` while capping sustained throughput at `refill_rate` tokens/second.
- **Login Brute-Force Protection**: **Atomic Redis Sliding Window Log (ZSET)** for attempt & failure counting plus an expiring cooldown key. Login attempts are low-volume (`5–20` per 15 min), making ZSET memory negligible while guaranteeing exact rolling-window semantics and preventing concurrent race conditions.

> **Important Semantics**: Token bucket `capacity` and `refill_rate` govern *burst allowance* and *sustained throughput*, not a strict fixed-window count. Over an interval $t$ with initial full capacity $C$ and refill rate $r$, the theoretical upper bound on admitted single-cost requests is:
> $$\text{max\_admissions} \le C + \lfloor r \cdot t \rfloor$$

## 12. Algorithm Pseudocode

### Request Flow Diagram

```mermaid
flowchart TD
    Req["Incoming HTTP Request"] --> Proxy["Nginx Overwrites Untrusted\nX-Forwarded-For / X-Real-IP"]
    Proxy --> Route["FastAPI Resolves Normalized\nMethod + Route Template\n(e.g. GET /api/v1/doctors/{doctor_id})"]
    Route --> RLEnabled{"RATE_LIMIT_ENABLED\n== true?"}
    RLEnabled -- No --> Handler["Proceed to Route Handler\n(Benchmark Baseline Only)"]
    RLEnabled -- Yes --> Identity["Extract Identity:\n- Verified JWT sub (if authenticated)\n- Trusted Client IP (HMAC-hashed)\n- Normalized route_id"]
    Identity --> Policies["Resolve Applicable Policies:\n- Global IP\n- User (if auth)\n- Global Route\n- User-Route (if auth)\n- IP-Route"]
    Policies --> Lua["Execute token_bucket.lua\nAtomically via Redis EVALSHA"]
    Lua --> RedisErr{"Redis Error /\nTimeout?"}
    RedisErr -- Yes --> FailPolicy{"Low-risk read &\nfail-open enabled?"}
    FailPolicy -- Yes --> Handler
    FailPolicy -- No --> R503["Return HTTP 503\nSERVICE_UNAVAILABLE\nCache-Control: no-store"]
    RedisErr -- No --> Allowed{"All Buckets\nHave >= Cost?"}
    Allowed -- Yes --> Deduct["Atomic Deduction on All Buckets\nSet X-RateLimit-* Headers"]
    Deduct --> Handler
    Allowed -- No --> Reject["No Tokens Consumed\nCompute Max Retry-After\nReturn HTTP 429 + Cache-Control: no-store"]
```

*Source: [`docs/diagrams/rate_limit_flow.mmd`](diagrams/rate_limit_flow.mmd)*

### Token Bucket Flowchart

```mermaid
flowchart TD
    Start(["Start: EVALSHA token_bucket.lua\nKEYS[1..N], costs, capacities, refill_rates"]) --> Time["Read Redis Server TIME\nnow = sec + usec / 1e6"]
    Time --> Loop1["Phase 1: Evaluate All Buckets (i = 1..N)"]
    Loop1 --> Fetch["HMGET key tokens last_refill"]
    Fetch --> Valid{"State Present\n& Numeric?"}
    Valid -- No --> Init["tokens = capacity\nlast_refill = now"]
    Valid -- Yes --> Refill["elapsed = max(0, now - last_refill)\ntokens = min(capacity, prev + elapsed * rate)\nlast_refill = max(last_refill, now)"]
    Init --> Check{"tokens >= cost?"}
    Refill --> Check
    Check -- Yes --> StoreTemp["Save candidate remaining\n= tokens - cost"]
    Check -- No --> CalcWait["deficit = cost - tokens\nwait = deficit / refill_rate\nmax_wait = max(max_wait, wait)\nall_allowed = false"]
    StoreTemp --> Next1{"More keys?"}
    CalcWait --> Next1
    Next1 -- Yes --> Loop1
    Next1 -- No --> Decision{"all_allowed\n== true?"}
    Decision -- Yes --> Commit["Phase 2: Commit All Buckets\nHMSET tokens, last_refill\nEXPIRE ceil(capacity / rate * 2) + 60"]
    Commit --> RetAllow(["Return [1, 0, binding_limit, binding_remaining, binding_reset]"])
    Decision -- No --> RefreshDenied["Do NOT deduct tokens\nOptionally refresh refilled state\nonly if initialized/corrupt"]
    RefreshDenied --> RetDeny(["Return [0, ceil(max_wait), binding_limit, binding_remaining, ceil(max_wait)]"])
```

*Source: [`docs/diagrams/token_bucket.mmd`](diagrams/token_bucket.mmd)*

### Pseudocode (`token_bucket.lua`)

```text
now = redis_time_seconds()  # single authoritative clock
states = []
all_allowed = true
max_wait = 0.0

for i in 1..N:
    capacity, refill_rate, cost, ttl = parse_args(i)
    prev_tokens, last_refill = HMGET(KEYS[i], "tokens", "last_refill")
    if missing or invalid or NaN:
        tokens = capacity
        last_refill = now
    else:
        # Handle backward clock movement conservatively
        elapsed = max(0, now - last_refill)
        tokens = min(capacity, prev_tokens + elapsed * refill_rate)
        last_refill = max(last_refill, now)

    if tokens < cost:
        all_allowed = false
        wait = (cost - tokens) / refill_rate
        max_wait = max(max_wait, wait)
    states[i] = {tokens, last_refill, capacity, refill_rate, cost, ttl}

if all_allowed:
    for i in 1..N:
        new_tokens = states[i].tokens - states[i].cost
        HSET(KEYS[i], "tokens", new_tokens, "last_refill", states[i].last_refill)
        EXPIRE(KEYS[i], states[i].ttl)
    return ALLOW, retry_after=0, binding_policy_metadata
else:
    # No tokens deducted from ANY bucket
    return DENY, retry_after=ceil(max_wait), binding_policy_metadata
```

### Policy Matrix per Endpoint

| Endpoint | Global IP | User | Global Route | User-Route | IP-Route | Extra |
|---|---|---|---|---|---|---|
| `POST /api/v1/auth/register` | Yes | No | Yes | No | Yes (auth policy) | Idempotency optional/safe via unique email |
| `POST /api/v1/auth/login` | Yes | No | Yes | No | Yes (auth policy) | `login_attempts.lua` (account + IP + cooldown) |
| `GET /api/v1/auth/me` | Yes | Yes | Yes | Yes | No | Auth required |
| `GET /api/v1/clinics` | Yes | Opt | Yes | Opt | Yes (if anon) | Optional fail-open if configured |
| `GET /api/v1/clinics/{clinic_id}` | Yes | Opt | Yes | Opt | Yes (if anon) | Normalized route template |
| `POST /api/v1/clinics` | Yes | Yes | Yes | Yes | No | Admin only + Idempotency-Key |
| `GET /api/v1/doctors` | Yes | Opt | Yes | Opt | Yes (if anon) | Doctors route policy |
| `GET /api/v1/doctors/{doctor_id}` | Yes | Opt | Yes | Opt | Yes (if anon) | Normalized route template |
| `POST /api/v1/doctors` | Yes | Yes | Yes | Yes | No | Admin only + Idempotency-Key |
| `POST /api/v1/appointments` | Yes | Yes | Yes | Yes | No | Strict appointment policy + Idempotency-Key |
| `GET /api/v1/appointments` | Yes | Yes | Yes | Yes | No | Ownership scoped |
| `GET /api/v1/appointments/{appointment_id}` | Yes | Yes | Yes | Yes | No | Ownership checked |
| `POST /api/v1/appointments/{appointment_id}/cancel` | Yes | Yes | Yes | Yes | No | Inherently idempotent + scoped Idempotency-Key |

## 13. Distributed Concurrency Strategy

- **Single-Threaded Redis Lua**: Redis executes `EVALSHA` atomically—no other command runs between reading the bucket hashes, calculating refills, checking all policies, and writing deducted tokens.
- **No Clock Drift**: Every FastAPI instance delegates time calculation to Redis `TIME`. Backward clock jumps produce `elapsed = max(0, now - last_refill)` and retain `max(last_refill, now)` so tokens cannot be artificially minted.
- **Safe `NOSCRIPT` Recovery**: The Python client caches the script SHA-1 and catches `NoScriptError` (e.g., after Redis restart or `SCRIPT FLUSH`), reloads the script via `SCRIPT LOAD`, and retries once transparently.
- **All-or-Nothing Multi-Bucket Commit**: If a user is allowed by the user bucket but blocked by the global route bucket, **neither** bucket is deducted.
- **Expiration Safety**: TTL is always at least `ceil(capacity / refill_rate * 2) + 60` seconds—strictly longer than the time required to fully refill an empty bucket—so key expiration can never prematurely reset a depleted quota.
- **Redis Cluster Note**: Multi-key Lua scripts in a standalone Redis instance work without hash tags. Migrating to Redis Cluster would require either hash-tag co-location (`{hash_tag}`)—which creates hot shards for global route keys—or splitting evaluation into per-slot scripts with compensating logic.

## 14. Authentication and Authorization Design

- **Password Hashing**: Argon2id (`argon2-cffi`) executed via `asyncio.to_thread()` so CPU-intensive hashing never blocks the FastAPI event loop.
- **Registration**: Always forces `role = "patient"` regardless of request payload (prevents privilege escalation). Email addresses are stripped and lowercased before persistence and lookup.
- **JWT Tokens**: Signed with `PyJWT` using an explicit algorithm allowlist (`["HS256"]`). Required claims: `sub` (user UUID), `role`, `iat`, `exp`, `jti` (unique token ID), plus optional `iss` and `aud`.
- **Database Authority**: Every authenticated request loads the user from PostgreSQL to verify `is_active == True` and retrieve the authoritative current `role`.
- **RBAC & Ownership**:
  - Patients can read/create/cancel **only their own** appointments.
  - Receptionists/doctors/admins can view appointments within their authorized scope.
  - Only `admin` can create clinics and doctors.
- **Generic Auth Errors**: Invalid credentials, nonexistent emails, and inactive accounts return identical HTTP `401` responses with generic messages.

## 15. Login Brute-Force Protection

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant Nginx
    participant API as FastAPI (api-1 / api-2)
    participant Redis as Redis (login_attempts.lua)
    participant Auth as Argon2id (Threadpool)
    participant DB as PostgreSQL

    Client->>Nginx: POST /api/v1/auth/login (email, password)
    Nginx->>API: Forward with trusted client IP
    API->>API: Normalize email, compute HMAC(email) & HMAC(ip)
    API->>Redis: EVALSHA login_attempts.lua reserve(account_key, ip_key, fail_key, cooldown_key)
    Redis-->>API: Result (allowed / blocked + retry_after)
    alt Throttled or In Cooldown
        API-->>Client: HTTP 429 Too Many Requests (Retry-After, Cache-Control: no-store)
    else Slot Atomically Reserved
        API->>DB: Fetch user by normalized email
        alt User Exists & Active
            API->>Auth: Verify password against stored Argon2 hash
        else User Missing or Inactive
            API->>Auth: Verify password against dummy Argon2 hash (timing parity)
        end
        alt Credentials Valid & Active
            API->>Redis: EVALSHA login_attempts.lua record_success(fail_key, cooldown_key, attempt_id)
            Note over Redis: Clears account fail/cooldown only;<br/>preserves IP counter
            API->>API: Sign JWT (sub, role, iat, exp, jti)
            API-->>Client: HTTP 200 OK (access_token)
        else Invalid Credentials
            API->>Redis: EVALSHA login_attempts.lua record_failure(fail_key, cooldown_key, max_fails, cooldown_s)
            Note over Redis: Sets cooldown key if threshold reached
            API-->>Client: HTTP 401 Unauthorized (Generic error message)
        end
    end
```

*Source: [`docs/diagrams/login_sequence.mmd`](diagrams/login_sequence.mmd)*

### Key Distinctions
- **Total login-attempt limit** (`LOGIN_ACCOUNT_MAX_ATTEMPTS=5`, `LOGIN_IP_MAX_ATTEMPTS=20` per `LOGIN_WINDOW_SECONDS=900`): Reserved **atomically before Argon2id verification** so concurrent login bursts cannot race past a check-then-increment check.
- **Failed-login cooldown** (`LOGIN_MAX_FAILED_ATTEMPTS=5`, `LOGIN_COOLDOWN_SECONDS=900`): Separate sliding window incremented only on invalid credentials; hitting the threshold sets a temporary cooldown key (never permanently locking accounts).
- **Concurrent success/failure safety**: On successful login, we delete only failed events *at or before* the successful login's timestamp (`ZREMRANGEBYSCORE ... -inf success_ts`) rather than blindly deleting the whole key, so concurrent newer failures are never erased. The shared IP counter is never reset on success.
- **Timing parity**: Nonexistent or inactive accounts still execute Argon2id verification against a precomputed dummy hash.
- **Account-targeted DoS risk**: Because account-level throttling operates on the account identifier, an attacker knowing a victim's email can temporarily trigger cooldowns for that user. Temporary cooldowns (not permanent locks) and IP-level throttling mitigate this, though CAPTCHA or step-up verification would be needed at larger scale.

## 16. Idempotency Architecture

```mermaid
sequenceDiagram
    autonumber
    participant Client
    participant API as FastAPI (api-1 / api-2)
    participant Redis
    participant PG as PostgreSQL

    Client->>API: POST /api/v1/appointments\nAuthorization: Bearer JWT\nIdempotency-Key: <key>\nclient_operation_id: <op_id>
    API->>API: Verify JWT & patient role
    API->>Redis: Check token bucket (user, ip, route, user-route)
    alt Bucket Exhausted
        Redis-->>API: Deny (retry_after)
        API-->>Client: HTTP 429 (No idempotency record written)
    end
    Redis-->>API: Allow
    API->>API: Validate payload & compute canonical SHA-256 hash
    API->>PG: BEGIN TRANSACTION
    API->>PG: INSERT INTO idempotency_records (...) ON CONFLICT DO NOTHING
    alt Acquired New Lock Row
        API->>PG: Validate doctor/clinic active & relationship matches
        API->>PG: INSERT INTO appointments (...) [Exclusion constraint checks overlap]
        API->>PG: INSERT INTO audit_logs (...)
        API->>PG: UPDATE idempotency_records SET response_status_code=201, response_body=..., resource_id=..., completed_at=NOW()
        API->>PG: COMMIT
        API-->>Client: HTTP 201 Created (appointment payload)
    else Existing Row Found
        API->>PG: SELECT ... FROM idempotency_records FOR UPDATE
        alt Request Hash Mismatch
            API->>PG: ROLLBACK
            API-->>Client: HTTP 409 Conflict (IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_PAYLOAD)
        else Hash Matches
            API->>PG: COMMIT
            API-->>Client: HTTP 201 + Idempotency-Replayed: true (stored body)
        end
    end
```

*Source: [`docs/diagrams/appointment_sequence.mmd`](diagrams/appointment_sequence.mmd)*

### Transaction Atomicity Rules
- **PostgreSQL is the sole durable source of truth**—idempotency holds even after Redis restarts or flushes.
- Because `INSERT ... ON CONFLICT DO NOTHING` and the business operation run inside **one single transaction**, a concurrent duplicate request blocks on the unique index until the first transaction commits or rolls back:
  - If Tx1 **commits**, Tx2 finds the completed row via `SELECT ... FOR UPDATE`, compares canonical SHA-256 hashes, and either replays the response (`Idempotency-Replayed: true`) or returns HTTP `409 Conflict`.
  - If Tx1 **rolls back** (validation error, overlap conflict, crash before commit), the placeholder idempotency row is rolled back automatically—subsequent retries execute cleanly.
  - HTTP `429` and `503` happen *before* the DB transaction starts, so throttling/outages are never cached as idempotent outcomes.
- **Long-Term Guarantee Beyond Cache Expiry**: Once `idempotency_records` rows expire after `IDEMPOTENCY_RETENTION_HOURS` (default 168h / 7 days), `appointments` still enforces `UNIQUE(patient_id, client_operation_id)` plus `operation_request_hash`. A late retry reconstructs the safe response from the persisted appointment row (or returns `409` on hash mismatch).
- **Cancellation Idempotency**: `POST /api/v1/appointments/{appointment_id}/cancel` uses both an inherently idempotent state transition (already `cancelled` → returns `200` with no duplicate audit event) and an idempotency scope containing the target `appointment_id`.
- **Scope Boundary**: Duplicate prevention covers retries carrying the same logical identifier (`Idempotency-Key` / `client_operation_id`). Two completely distinct keys representing the same user intent are treated as separate requests (though doctor slot exclusion still prevents double-booking the same slot). Future external side effects (SMS/email) would require a transactional outbox pattern.

## 17. Poor Connectivity and Retry Handling

```mermaid
sequenceDiagram
    autonumber
    participant Client as Retry Client (Poor Network)
    participant Nginx
    participant API1 as FastAPI api-1
    participant API2 as FastAPI api-2
    participant PG as PostgreSQL

    Note over Client: Persist client_operation_id & Idempotency-Key locally
    Client->>Nginx: Attempt 1: POST /api/v1/appointments (Key=K1, OpID=O1)
    Nginx->>API1: Route to api-1
    API1->>PG: TX: Insert idempotency_record + appointment + audit_log
    PG-->>API1: COMMIT succeeded (1 row created)
    API1--xClient: Network timeout / dropped response

    Note over Client: Exponential backoff + full jitter
    Client->>Nginx: Attempt 2: Retry same POST (Key=K1, OpID=O1)
    Nginx->>API2: Route to api-2
    API2->>PG: TX: Lookup idempotency_record (user_id, scope, K1)
    alt Cache Record Exists (Within Retention)
        PG-->>API2: Completed record (hash matches)
        API2-->>Client: HTTP 201 Created + Idempotency-Replayed: true
    else Cache Record Expired (After Retention)
        API2->>PG: Lookup appointment by (patient_id, client_operation_id=O1)
        PG-->>API2: Existing appointment (operation_request_hash matches)
        API2-->>Client: HTTP 200/201 Reconstructed response + Idempotency-Replayed: true
    end
    Note over PG: Total appointments for (patient_id, O1) == 1
```

*Source: [`docs/diagrams/idempotency_sequence.mmd`](diagrams/idempotency_sequence.mmd)*

The demonstration retry client (`scripts/retry_client.py`) implements:
- **Full jitter exponential backoff**: `delay = random.uniform(0, min(max_delay, base_delay * 2 ** attempt))`.
- **`Retry-After` compliance**: Always waits at least `max(backoff_delay, retry_after)`.
- **Retryable vs non-retryable classification**: Retries connection errors, timeouts, HTTP `429`, `502`, `503`, `504`. Never retries `400`, `401`, `403`, `404`, `409`, `422`, or failed login credentials.
- **Persistent operation state**: Writes `idempotency_key` and `client_operation_id` to a local state file before dispatching a write request so an interrupted process resumes the exact same logical operation.
- *Limitation*: `retry_client.py` demonstrates resilient HTTP consumption, not a full offline-first mobile sync engine.

## 18. Failure Handling and Recovery

```mermaid
flowchart TD
    Call["Rate Limiter Calls Redis\n(connect_timeout=2s, command_timeout=2s)"] --> OK{"Redis\nResponded?"}
    OK -- Yes --> Normal["Apply Token Bucket /\nLogin Limiter Decision\n(200/201 or 429)"]
    OK -- No --> Log["Log Structured Error\nIncrement redis_errors_total\n(no secrets logged)"]
    Log --> OpType{"Operation\nCategory?"}
    OpType -- "Login / Auth" --> Closed503["Fail Closed:\nHTTP 503 SERVICE_UNAVAILABLE\nCache-Control: no-store"]
    OpType -- "State-Changing Write\n(POST / cancel / admin)" --> Closed503
    OpType -- "Protected Read" --> Mode{"RATE_LIMIT_FAILURE_MODE\n== 'open' AND\nlow-risk public read?"}
    Mode -- No --> Closed503
    Mode -- Yes --> OpenAllow["Fail Open (Explicit Config Only):\nAllow Request + Set Warning Header\nIncrement fail_open_total metric"]
    Closed503 --> Recover["Next Request Probes Redis\n(No Infinite Retry Loop)\nAuto-recovers when Redis is healthy"]
    OpenAllow --> Recover
    NotePG["Note: PostgreSQL idempotency\nremains fully active regardless\nof Redis availability"]
```

*Source: [`docs/diagrams/redis_failure_flow.mmd`](diagrams/redis_failure_flow.mmd)*

- **Default: Fail Closed (`RATE_LIMIT_FAILURE_MODE=closed`)**: Returns HTTP `503` (never HTTP `429`) when Redis cannot be reached or times out, distinguishing outages from client quota exhaustion.
- **Never Fail Open for Security-Critical Endpoints**: Login, registration, appointment writes, cancellations, and admin endpoints always fail closed regardless of `RATE_LIMIT_FAILURE_MODE`.
- **Availability vs Security Trade-off**: Failing closed preserves brute-force and DoS protection during Redis outages at the cost of temporary API unavailability; failing open on low-risk reads (`GET /clinics`, `GET /doctors`) favors availability for patients browsing clinic info.
- **Redis Persistence & Restart**: Configured with AOF (`appendonly yes`), reducing data loss on clean restart. However, standalone Redis is a single point of failure; abrupt data loss resets active token buckets and login cooldown windows until new traffic arrives. **PostgreSQL idempotency guarantees remain unaffected.**

## 19. Security Considerations

- **Secrets & Config Validation**: All secrets, credentials, and rate limits come from environment variables. Startup fails immediately if production uses default secrets, weak JWT keys (< 32 chars), or `RATE_LIMIT_ENABLED=false`.
- **Trusted Proxy Handling**: Nginx sets `X-Real-IP $remote_addr` and `X-Forwarded-For $remote_addr` (overwriting client-spoofed headers). FastAPI validates the connecting peer against `TRUSTED_PROXY_IPS` before reading forwarding headers and normalizes IPv4/IPv6 addresses (including IPv4-mapped IPv6).
- **Sensitive Data Redaction**: Structured logs and audit metadata redact `Authorization`, `password`, `Idempotency-Key`, tokens, and request bodies. HMAC-hashed identifiers are used inside Redis keys.
- **Metrics Protection**: `/metrics` requires either an internal network source or an optional bearer/token header (`METRICS_AUTH_TOKEN`) and uses only low-cardinality labels (`method`, `route`, `status_code`, `policy`, `instance_id`).
- **Headers & Body Limits**: Nginx caps body size (`1m`); API sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on auth and throttling responses.
- **Production Requirements**: Terminate TLS/HTTPS at Nginx or a cloud load balancer, store secrets in a vault/secret manager, and restrict DB/Redis network ingress strictly to application nodes.

## 20. Performance Testing Methodology

All benchmarks run against the exact same Docker Compose topology (`nginx` → `api-1`, `api-2` → `postgres`, `redis`), dataset, worker count, hardware, and workload schedule. Only `RATE_LIMIT_ENABLED` toggles between Baseline (`false`) and Rate-Limited (`true`).

1. **Benchmark A — Baseline** (`RATE_LIMIT_ENABLED=false`, isolated benchmark env only): Measures raw application throughput and latency with auth, DB, and idempotency intact.
2. **Benchmark B — Rate-Limited** (`RATE_LIMIT_ENABLED=true`): Same offered load with Redis Lua enforcement active.
3. **Benchmark C — Burst Tests** (HTTPX deterministic async driver): Simultaneous bursts of `100`, `500`, and `1,000` requests against isolated buckets distributed across `api-1` and `api-2`, verifying `observed_admissions <= initial_capacity + refill_rate * elapsed_time`.
4. **Benchmark D — Poor Connectivity & Retries**: Simulates dropped responses, timeouts, HTTP `429`/`503` retries, and concurrent duplicate bookings; verifies PostgreSQL row count == `1` per logical operation.
5. **Benchmark E — Login Protection**: Concurrent and sequential invalid-password bursts against synthetic local accounts verifying account and IP throttling.
6. **Benchmark F — Normal Traffic Overhead**: Workload strictly below configured limits measuring the true latency/CPU overhead added by Redis Lua (separate from `429` fast rejections).
7. **Benchmark G — Sustained Overload**: Identical high offered load comparing backend stability, error rates, and latency of *successful* requests vs *rejected* requests.

## 21. Technical Trade-offs

See detailed companion analysis in [`docs/TRADE_OFFS.md`](TRADE_OFFS.md). Key trade-offs:

1. **Token Bucket vs Sliding Window Log**: Chosen for O(1) memory and controlled patient bursts; trades strict rolling-window request counts for capacity + continuous refill rate.
2. **Atomic Lua Multi-Key vs Separate Calls**: Single round-trip guarantees zero partial consumption; requires single Redis instance (or careful hash-tag design in Cluster).
3. **Fail-Closed vs Fail-Open**: Protects login/writes during Redis failure at the expense of temporary `503` unavailability.
4. **PostgreSQL Idempotency vs Redis Idempotency**: Slightly higher DB write latency in exchange for durable ACID guarantees immune to Redis restarts or evictions.
5. **Standalone Redis vs Redis Cluster/Sentinel**: Simpler operational footprint appropriate for internship scope; introduces single-point-of-failure limitation.
6. **HMAC-Hashed Redis Keys**: Protects email/IP privacy in Redis memory/backups at the cost of slight CPU hashing and inability to visually inspect raw keys during debugging.

## 22. Edge Cases

| Edge Case | Expected Behavior |
|---|---|
| Simultaneous requests competing for the final token | Redis Lua serializes access; exactly one request succeeds, others receive `429` |
| Same user routed across `api-1` and `api-2` | Shared Redis key enforces one global quota |
| Multiple users behind shared clinic Wi-Fi / NAT IP | Distinct per-user buckets prevent cross-user starvation up to the higher global IP limit |
| Spoofed `X-Forwarded-For` / `X-Real-IP` headers | Nginx overwrites; FastAPI rejects forwarding headers from untrusted peers |
| Different `doctor_id` values on `/doctors/{doctor_id}` | Route template normalization maps all IDs to one bounded `route_id` |
| Redis `SCRIPT FLUSH` / restart (`NOSCRIPT`) | Client transparently reloads script via `SCRIPT LOAD` and retries once |
| Backward clock jump on Redis host | `max(0, now - last_refill)` prevents negative refill or artificial token minting |
| Redis connection error / timeout | Fail closed (`503`) for login/writes; optional fail-open only for configured low-risk reads |
| Redis memory exhaustion (`noeviction`) | Lua write fails safely → treated as Redis failure (`503`), no silent eviction |
| DB crash before commit | Both business record and idempotency row roll back; retry succeeds |
| Crash after commit / dropped HTTP response | Retry hits committed idempotency record (or `client_operation_id`) and replays safely |
| Same `Idempotency-Key`, different payload | Returns HTTP `409 Conflict` |
| Same `Idempotency-Key`, different authenticated users | Scoped by `user_id`; completely independent operations |
| Expired idempotency record + late retry | Reconstructed safely from `appointments(patient_id, client_operation_id)` |
| Overlapping booking for same doctor | PostgreSQL `EXCLUDE USING gist` rejects second booking with HTTP `409` |
| Repeated cancellation of same appointment | Returns HTTP `200` idempotently without duplicate audit entries |
| Concurrent login attempts exceeding max attempts | Pre-verification atomic ZSET reservation blocks excess attempts with `429` |
| Invalid / weak env config or prod `RATE_LIMIT_ENABLED=false` | Fails fast on startup with clear validation error |

## 23. Project Limitations

- **Single Redis instance**: No automatic Sentinel failover or Redis Cluster sharding.
- **No external notifications**: Email/SMS reminders are intentionally excluded (would require transactional outbox).
- **Synthetic data only**: Not certified for real clinical records, HIPAA, or DPDP compliance.
- **Demo retry client**: Not a full mobile offline queue with UI conflict resolution.
- **Local benchmark environment**: Numbers reflect single-host Docker networking, not geographically distributed cloud infrastructure.

## 24. Future Scalability Improvements

- **Redis Sentinel / Managed Redis HA** for automatic failover, or Redis Cluster with sharded per-slot evaluation and asynchronous global route aggregation.
- **Read Replicas** for clinic and doctor catalog browsing.
- **PgBouncer** connection pooling for high API replica counts.
- **Transactional Outbox** for reliable SMS/email appointment notifications.
- **Multi-tier Edge Rate Limiting** (Cloudflare/WAF + Nginx `limit_req` + Redis Token Bucket) for L4/L7 volumetric DDoS absorption.
- **Keyed Token Rotation & Secret Manager** integration for JWT and HMAC keys.
- **OpenTelemetry Distributed Tracing** across Nginx, FastAPI, Redis, and PostgreSQL.

## 25. Acceptance Criteria

See Section 37 of the project specification. Every criterion maps to concrete code, automated tests, and benchmark evidence tracked in [`docs/SUBMISSION.md`](SUBMISSION.md). No criterion is marked complete until implemented and verified via real execution.

---

## Deployment Architecture

```mermaid
flowchart TB
    Host["Host Machine\nhttp://localhost:8080"]
    subgraph PublicNet["External Mapping"]
        Port8080["Port 8080 -> nginx:80"]
    end

    subgraph InternalNet["Docker Internal Network (healthcare_internal)"]
        Nginx["nginx:1.27-alpine\n(Load Balancer, Proxy Headers,\nBody Limit 1m, No Unsafe Retry)"]
        API1["api-1\n(python:3.12-slim, non-root,\nUvicorn, INSTANCE_ID=api-1)"]
        API2["api-2\n(python:3.12-slim, non-root,\nUvicorn, INSTANCE_ID=api-2)"]
        Migrate["migrate (one-shot)\n(alembic upgrade head)"]
        Redis[("redis:7.4-alpine\n(appendonly yes,\nmaxmemory-policy noeviction)")]
        PG[("postgres:16-alpine\n(btree_gist extension)")]
        Locust["locust (profile: benchmark)\n(Load Testing Driver)"]
    end

    subgraph Volumes["Persistent Volumes"]
        PGVol[("postgres_data")]
        RedisVol[("redis_data")]
    end

    Host --> Port8080 --> Nginx
    Nginx --> API1
    Nginx --> API2
    Migrate -->|"runs before APIs start"| PG
    API1 --> PG
    API2 --> PG
    API1 --> Redis
    API2 --> Redis
    PG --- PGVol
    Redis --- RedisVol
    Locust -.->|"benchmark profile"| Nginx
```

*Source: [`docs/diagrams/deployment.mmd`](diagrams/deployment.mmd)*
