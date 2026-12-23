"""Deterministic concurrent HTTPX burst test driver (100, 500, 1000 requests)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from load_tests.scenarios import expected_max_admissions


async def run_burst(
    *,
    url: str,
    concurrency: int,
    headers: dict[str, str] | None = None,
    capacity: float | None = None,
    refill_rate: float | None = None,
) -> dict:
    statuses: Counter[int] = Counter()
    instances: Counter[str] = Counter()
    success_latencies_ms: list[float] = []
    rejected_latencies_ms: list[float] = []
    errors: list[str] = []
    retry_after_values: list[int] = []

    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(timeout=20.0, limits=limits) as client:
        gate = asyncio.Event()

        async def _fire():
            await gate.wait()
            t0 = time.perf_counter()
            try:
                resp = await client.get(url, headers=headers)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                statuses[resp.status_code] += 1
                inst = resp.headers.get("X-Instance-ID")
                if inst:
                    instances[inst] += 1
                if resp.status_code == 200:
                    success_latencies_ms.append(dt_ms)
                elif resp.status_code == 429:
                    rejected_latencies_ms.append(dt_ms)
                    ra = resp.headers.get("Retry-After")
                    if ra and ra.isdigit():
                        retry_after_values.append(int(ra))
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")

        tasks = [asyncio.create_task(_fire()) for _ in range(concurrency)]
        start = time.perf_counter()
        gate.set()
        await asyncio.gather(*tasks)
        elapsed_sec = time.perf_counter() - start

    def _stats(values: list[float]) -> dict:
        if not values:
            return {"count": 0, "avg_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
        ordered = sorted(values)
        p95_idx = min(len(ordered) - 1, int(0.95 * len(ordered)))
        return {
            "count": len(ordered),
            "avg_ms": round(sum(ordered) / len(ordered), 2),
            "p95_ms": round(ordered[p95_idx], 2),
            "max_ms": round(ordered[-1], 2),
        }

    admitted = statuses.get(200, 0)
    result: dict = {
        "url": url,
        "concurrency": concurrency,
        "elapsed_seconds": round(elapsed_sec, 4),
        "status_counts": {str(k): v for k, v in sorted(statuses.items())},
        "instance_distribution": dict(sorted(instances.items())),
        "admitted_count": admitted,
        "rejected_429_count": statuses.get(429, 0),
        "error_count": len(errors),
        "success_latency": _stats(success_latencies_ms),
        "rejected_latency": _stats(rejected_latencies_ms),
        "sample_retry_after": retry_after_values[:5],
    }

    if capacity is not None and refill_rate is not None:
        max_bound = expected_max_admissions(
            initial_capacity=capacity,
            refill_rate_per_sec=refill_rate,
            elapsed_seconds=elapsed_sec,
        )
        result["expected_max_admissions"] = max_bound
        result["within_bound"] = admitted <= max_bound

    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run concurrent burst test against healthcare API."
    )
    parser.add_argument("--url", default="http://localhost:8080/api/v1/doctors")
    parser.add_argument("--bursts", default="100,500,1000")
    parser.add_argument("--capacity", type=float, default=None)
    parser.add_argument("--refill-rate", type=float, default=None)
    parser.add_argument("--token", default=None)
    parser.add_argument("--output", type=Path, default=Path("reports/burst/burst_results.json"))
    args = parser.parse_args()

    headers = {"Authorization": f"Bearer {args.token}"} if args.token else None
    results = []
    for raw in args.bursts.split(","):
        n = int(raw.strip())
        res = asyncio.run(
            run_burst(
                url=args.url,
                concurrency=n,
                headers=headers,
                capacity=args.capacity,
                refill_rate=args.refill_rate,
            )
        )
        results.append(res)
        print(json.dumps(res, indent=2))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
