# Technical Trade-offs

## 1. Rate-Limiting Algorithm Comparison

| Algorithm | Memory | Burst Handling | Boundary Accuracy | Implementation Complexity | Verdict |
|---|---|---|---|---|---|
| Fixed Window | Very low | Poor (2x spike at boundary) | Low | Very low | Rejected for API |
| Sliding Window Log | High (`O(N)`) | Exact | Exact | Medium | Used **only** for low-volume login tracking |
| Sliding Window Counter | Low | Moderate | Approximate | Medium | Good alternative, less intuitive burst tuning |
| **Token Bucket** | **Very low (`O(1)`)** | **Controlled bursts up to capacity** | **Exact continuous refill** | **Medium (Lua)** | **Selected primary API limiter** |
| Leaky Bucket | Low–Medium | Disallows legitimate bursts | Smooth constant rate | High (queueing) | Rejected for synchronous REST |

## 2. Multi-Bucket Atomic Lua vs Individual Redis Calls
- **Chosen**: One `EVALSHA token_bucket.lua` covering IP, route, user, and user-route (or IP-route) atomically.
- **Benefit**: Zero partial token deductions when a single policy blocks; single network round-trip.
- **Trade-off**: Requires a standalone Redis instance (or careful hash-tag slot design on Redis Cluster).

## 3. Fail-Closed vs Fail-Open on Redis Failure
- **Chosen**: Fail **closed** (HTTP `503`) by default across all protected routes. Optional explicit `fail_open_public_reads` only applies to low-risk public `GET /clinics` and `GET /doctors`.
- **Never Fail Open**: Login, registration, appointment creation/cancellation, and admin writes.
- **Trade-off**: Prioritizes abuse/brute-force protection over availability during Redis outages.

## 4. PostgreSQL Durable Idempotency vs Redis-Only Idempotency
- **Chosen**: PostgreSQL `idempotency_records` + permanent `appointments(patient_id, client_operation_id)` constraint in the same ACID transaction as the business insert.
- **Benefit**: Survives Redis restarts, flushes, evictions, and application crashes between commit and HTTP response.
- **Trade-off**: Slightly higher write latency (~1–3 ms extra DB index/lock work) compared to an in-memory cache.

## 5. Standalone Redis vs Redis Cluster / Sentinel
- **Chosen**: Standalone Redis 7 with AOF persistence (`appendonly yes`) and `noeviction`.
- **Benefit**: Deterministic multi-key Lua atomicity with low operational complexity for internship scope.
- **Trade-off**: Single point of failure; abrupt data loss resets active token buckets and login cooldown windows until new traffic arrives.

## 6. HMAC-Hashed Redis Keys
- **Chosen**: HMAC-SHA256 digests for email and IP identifiers in Redis keys.
- **Benefit**: Prevents leaking raw patient emails or IP addresses in Redis key listings, dumps, or snapshots.
- **Trade-off**: Negligible hashing CPU cost and opaque keys during manual `redis-cli` debugging.
