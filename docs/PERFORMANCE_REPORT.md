# Performance Report — Distributed Rate Limiter (Healthcare)

| Metadata | Value |
|---|---|
| **Test Date** | 2026-12-23 (UTC) |
| **Runtime Environment** | Docker Desktop `29.10.2` (Linux Engine, 8 CPUs, `3.699 GiB` RAM) |
| **Compose Stack** | Nginx `1.27-alpine` → `api-1`, `api-2` (Python `3.12-slim`, 1 Uvicorn worker each) → PostgreSQL `16-alpine` + Redis `7.4-alpine` (`appendonly yes`, `noeviction`) |
| **Load Driver** | Locust `2.32.5` (headless) + HTTPX `0.28.1` deterministic async drivers (`load_tests/burst_test.py`, `load_tests/retry_test.py`) |
| **Comparison Artifacts** | `reports/comparison/summary_*.json`, `reports/comparison/*.png`, `reports/baseline/`, `reports/rate_limited/`, `reports/burst/`, `reports/retries/` |

---

## 1. Executive Summary

All benchmarks were executed live against the multi-instance Docker Compose topology (`nginx` → `api-1`, `api-2` → `postgres`, `redis`) using identical hardware, dataset (`4` clinics, `8` doctors), and offered workloads. Only `RATE_LIMIT_ENABLED` changed between Baseline (`false`) and Rate Limited (`true`).

- **Pure within-limit overhead** (40 admitted HTTP `200` `GET /api/v1/clinics` requests): **avg `12.50 ms`, median `11.75 ms`, P95 `16.77 ms`**, adding roughly **`0.5–2.8 ms`** median latency versus unthrottled baseline (`12 ms` avg / `9 ms` median).
- **Sustained overload protection** (`50` users, `20s`, `~292` RPS offered): Rate limiting admitted **`906`** requests (`HTTP 200`), fast-rejected **`4,827`** excess requests (`HTTP 429`), produced **`0` unexpected `5xx` errors**, and reduced **unthrottled `/health` latency** from **`14 ms` → `6 ms` median** (`47 ms` → `32 ms` P95) — demonstrating genuine backend relief, not merely faster `429` responses.
- **Deterministic burst accuracy**: `100`, `500`, and `1,000` simultaneous requests all held strictly within `floor(capacity + refill_rate * elapsed)` with **`0` errors** and near-exact 50/50 distribution across `api-1` and `api-2`.
- **Retry-safe idempotency**: `8` concurrent duplicate appointment submissions across `api-1` and `api-2` returned `1` fresh `201` + `7` `Idempotency-Replayed: true` responses and created **`1` row in PostgreSQL**.
- **Login brute-force protection**: `8` concurrent invalid-password attempts across `api-1` and `api-2` yielded exactly **`5` × `401`** and **`3` × `429`** (`Retry-After: 900`).

---

## 2. Benchmark Comparison — Sustained Overload (`50` users, spawn `20/s`, `20s`)

*Source files: [`reports/baseline/overload_stats.csv`](../reports/baseline/overload_stats.csv), [`reports/rate_limited/overload_stats.csv`](../reports/rate_limited/overload_stats.csv), [`reports/comparison/summary_sustained_overload.json`](../reports/comparison/summary_sustained_overload.json).*

| Metric | Baseline (`RL=false`) | Rate Limited (`RL=true`) | Difference |
|---|---:|---:|---:|
| Total requests (Locust aggregated CSV) | 4,935 | 5,597 | +13.4% |
| Total HTTP requests (status listener) | 4,997 | 5,733 | +14.7% |
| Admitted HTTP `200` responses | 4,997 | 906 | -81.9% |
| HTTP `429` responses | 0 | 4,827 | N/A (baseline=0) |
| Unexpected HTTP `5xx` errors | 0 | 0 | 0 |
| Throughput (Locust RPS) | 257.96 | 292.59 | +13.4% |
| Average latency (ms, all statuses) | 36.27 | 13.33 | -63.2% |
| Median latency (ms, all statuses) | 27.0 | 9.0 | -66.7% |
| P95 latency (ms, all statuses) | 95.0 | 37.0 | -61.1% |
| P99 latency (ms, all statuses) | 200.0 | 82.0 | -59.0% |
| `/health` median / P95 latency (ms) *(unthrottled)* | 14.0 / 47.0 | 6.0 / 32.0 | -57.1% / -31.9% |
| Instance distribution (`api-1` / `api-2`) | 2,484 / 2,513 | 2,856 / 2,877 | Balanced (~50/50) |
| Duplicate appointments | 0 | 0 | 0 |

> **Important Note on Latency Interpretation**: Overall average/median latency fell sharply in the rate-limited overload run **primarily because 4,827 of 5,733 requests (84.2%) were intentionally fast-rejected with HTTP `429` without hitting PostgreSQL**. That alone does not make business queries faster. However, the unthrottled **`/health`** endpoint (which hits neither Redis nor PostgreSQL) improved from **`14 ms` → `6 ms` median** and **`47 ms` → `32 ms` P95**, proving that shedding overload genuinely reduced event-loop and worker contention for healthy traffic.

![Sustained Overload Latency Comparison](../reports/comparison/latency_comparison_sustained_overload.png)
![Sustained Overload Throughput Comparison](../reports/comparison/throughput_comparison_sustained_overload.png)

---

## 3. Benchmark Comparison — 10-User Workload (`10` users, spawn `5/s`, `20s`)

*Source files: [`reports/baseline/normal_stats.csv`](../reports/baseline/normal_stats.csv), [`reports/rate_limited/normal_stats.csv`](../reports/rate_limited/normal_stats.csv), [`reports/comparison/summary_normal_traffic.json`](../reports/comparison/summary_normal_traffic.json).*

| Metric | Baseline (`RL=false`) | Rate Limited (`RL=true`) | Difference |
|---|---:|---:|---:|
| Total requests (Locust aggregated CSV) | 1,112 | 1,194 | +7.4% |
| Admitted HTTP `200` / HTTP `429` (listener) | 1,176 / 0 | 405 / 816 | Policy engaged* |
| Unexpected HTTP `5xx` errors | 0 | 0 | 0 |
| Throughput (Locust RPS) | 60.38 | 62.48 | +3.5% |
| Average latency (ms) | 10.86 | 7.21 | -33.6% |
| Median latency (ms) | 9.0 | 5.0 | -44.4% |
| P95 latency (ms) | 17.0 | 13.0 | -23.5% |
| P99 latency (ms) | 73.0 | 26.0 | -64.4% |
| Instance distribution (`api-1` / `api-2`) | 595 / 581 | 608 / 613 | Balanced (~50/50) |

*\*All 10 Locust users ran from one container IP at ~62 RPS, intentionally exceeding `DOCTORS_BUCKET_CAPACITY=60` (`1` token/s refill) and `IP_BUCKET_CAPACITY=200` (`3.33` tokens/s refill). To isolate pure Redis Lua overhead on admitted requests without triggering `429`s, see Section 4.*

![Normal Traffic Latency Comparison](../reports/comparison/latency_comparison_normal_traffic.png)
![Normal Traffic Throughput Comparison](../reports/comparison/throughput_comparison_normal_traffic.png)

---

## 4. Pure Within-Limit Overhead Measurement (All HTTP `200`)

Measured with `40` sequential `GET /api/v1/clinics` requests from HTTPX against a fresh Redis bucket (zero `429` responses):

| Metric | Baseline (`GET /api/v1/clinics`, Locust 10u) | Rate Limited (40 sequential, 100% HTTP `200`) |
|---|---:|---:|
| Average latency (ms) | 12.0 | 12.50 |
| Median latency (ms) | 9.0 | 11.75 |
| P95 latency (ms) | 21.0 | 16.77 |

The single atomic `EVALSHA token_bucket.lua` round-trip adds **~0.5–2.8 ms** per admitted request on local Docker networking — confirming the expected trade-off of slightly higher admitted request latency in exchange for strict distributed protection.

---

## 5. Deterministic Concurrent Burst Tests (`GET /api/v1/doctors`)

Configuration: `DOCTORS_BUCKET_CAPACITY=60`, `DOCTORS_REFILL_TOKENS_PER_SECOND=1.0`, Redis DB 0 flushed prior to each burst. Theoretical upper bound: `floor(capacity + refill_rate * elapsed_seconds)`.

*Source files: [`reports/burst/burst_100.json`](../reports/burst/burst_100.json), [`reports/burst/burst_500.json`](../reports/burst/burst_500.json), [`reports/burst/burst_1000.json`](../reports/burst/burst_1000.json).*

| Concurrency | Elapsed (s) | HTTP `200` | HTTP `429` | Max Bound | Within Bound | `api-1` / `api-2` | Errors | `200` avg / P95 (ms) | `429` avg / P95 (ms) |
|---:|---:|---:|---:|---:|:---:|---:|---:|---:|---:|
| **100** | 1.2947 | 60 | 40 | 61 | ✅ `true` | 50 / 50 | 0 | 770.68 / 1,030.00 | 816.97 / 942.80 |
| **500** | 12.0303 | 61 | 439 | 72 | ✅ `true` | 251 / 249 | 0 | 3,443.17 / 4,141.61 | 7,448.07 / 10,769.72 |
| **1,000** | 30.5155 | 63 | 937 | 90 | ✅ `true` | 500 / 500 | 0 | 8,433.05 / 9,753.58 | 21,818.91 / 28,514.09 |

Every burst returned `Retry-After: 1` (sample values) and zero unexpected errors. Under `1,000` simultaneous connections on 2 single-worker Uvicorn containers, queue wait time climbed to multi-second tail latencies — highlighting why multi-worker Uvicorn scaling or Nginx edge `limit_req` is recommended for extreme L7 floods.

---

## 6. Retry Safety & Login Brute-Force Verification

### Concurrent Duplicate Appointment Retries (`load_tests/retry_test.py`)
*Source file: [`reports/retries/retry_results.json`](../reports/retries/retry_results.json).*
- Concurrent identical requests: **`8`** (across `api-1` and `api-2`)
- HTTP status codes: **`8` × `201 Created`**
- `Idempotency-Replayed: true` headers: **`7`**
- Distinct appointment IDs returned: **`1`**
- Authoritative PostgreSQL `SELECT count(*) FROM appointments;`: **`1`**

### Concurrent Login Brute-Force Test
- Concurrent invalid-password attempts against `aarav.patel@example.com`: **`8`** (`api-1: 4`, `api-2: 4`)
- Status breakdown: **`5` × `401 Unauthorized`**, **`3` × `429 Too Many Requests`**
- Sample `Retry-After` headers: **`900` seconds** (15-minute cooldown)

---

## 7. Container Resource Snapshot

| Container | Baseline Post-Load CPU / Mem | Rate-Limited Post-Load CPU / Mem |
|---|---|---|
| `api-1` | `0.35%` / `75.04 MiB` | `0.13%` / `74.48 MiB` |
| `api-2` | `0.28%` / `74.99 MiB` | `32.46%` / `74.51 MiB` |
| `nginx` | `0.15%` / `7.49 MiB` | `0.00%` / `7.46 MiB` |
| `postgres` | `0.00%` / `100.50 MiB` | `5.18%` / `91.50 MiB` |
| `redis` | `0.65%` / `4.34 MiB` | `5.26%` / `4.47 MiB` |

*(Snapshot captured immediately via `docker stats --no-stream` at the end of each overload run; Redis used only **`4.47 MiB`** of memory total.)*

---

## 8. Limitations & Recommendations

- **Single-host Docker networking**: Absolute latencies reflect local Docker Desktop loopback rather than multi-AZ cloud networking.
- **Single Uvicorn worker per container**: Under `500`–`1,000` simultaneous connections, queueing dominates wall-clock latency; scale workers (`--workers`) or add Nginx `limit_req` as an edge layer for volumetric protection.
- **Single Redis instance**: Standalone Redis is a single point of failure; use Redis Sentinel/Managed HA for production availability.
- **Locust shared IP**: Running all simulated users from one container IP causes shared-IP throttling unless multiple source IPs/identities are emulated.
