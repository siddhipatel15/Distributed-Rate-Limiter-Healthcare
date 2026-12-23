# Load Tests & Benchmarks

This directory contains reproducible load, burst, and retry benchmarks for the **Distributed Rate Limiter — Healthcare** API.

## Scripts
- `locustfile.py` — Locust user workload separating HTTP 429 throttling from unexpected 5xx failures and recording instance distribution (`api-1` vs `api-2`).
- `burst_test.py` — Deterministic concurrent HTTPX burst driver testing 100 / 500 / 1,000 simultaneous requests and verifying `admitted <= floor(capacity + refill_rate * elapsed)`.
- `retry_test.py` — Concurrent duplicate appointment submission test verifying exactly one appointment record is created across instances.

## Example Usage (PowerShell)
```powershell
# Baseline (RATE_LIMIT_ENABLED=false in benchmark compose)
python scripts/run_benchmarks.py --mode baseline --scenario normal --users 15 --spawn-rate 5 --run-time 30s

# Rate limited (RATE_LIMIT_ENABLED=true)
python scripts/run_benchmarks.py --mode rate_limited --scenario normal --users 15 --spawn-rate 5 --run-time 30s

# Burst test
python load_tests/burst_test.py --url http://localhost:8080/api/v1/doctors --bursts 100,500,1000 --capacity 60 --refill-rate 1.0

# Compare results & generate charts
python scripts/compare_results.py --baseline-csv reports/baseline/normal_stats.csv --limited-csv reports/rate_limited/normal_stats.csv --label "Normal Traffic"
```
