"""Retry & duplicate-prevention benchmark script for appointment booking."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import uuid
from pathlib import Path

import httpx


async def run_retry_test(
    *,
    base_url: str,
    email: str,
    password: str,
    concurrent_retries: int,
) -> dict:
    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
        login_resp = await client.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        )
        login_resp.raise_for_status()
        token = login_resp.json()["data"]["access_token"]
        auth_headers = {"Authorization": f"Bearer {token}"}

        docs_resp = await client.get("/api/v1/doctors", headers=auth_headers)
        docs_resp.raise_for_status()
        doctor = docs_resp.json()["data"]["items"][0]

        start_time = (dt.datetime.now(dt.UTC) + dt.timedelta(days=10)).replace(
            minute=0, second=0, microsecond=0
        )
        idem_key = f"retry-bench-{uuid.uuid4()}"
        op_id = f"op-bench-{uuid.uuid4()}"
        payload = {
            "doctor_id": doctor["id"],
            "clinic_id": doctor["clinic_id"],
            "appointment_start": start_time.isoformat(),
            "client_operation_id": op_id,
        }
        headers = {**auth_headers, "Idempotency-Key": idem_key}

        async def _submit():
            return await client.post("/api/v1/appointments", json=payload, headers=headers)

        responses = await asyncio.gather(*[_submit() for _ in range(concurrent_retries)])
        statuses = [r.status_code for r in responses]
        replayed = sum(1 for r in responses if r.headers.get("Idempotency-Replayed") == "true")
        appointment_ids = {r.json()["data"]["id"] for r in responses if r.status_code in (200, 201)}
        instances = {r.headers.get("X-Instance-ID", "unknown") for r in responses}

        return {
            "concurrent_retries": concurrent_retries,
            "idempotency_key": idem_key,
            "status_codes": statuses,
            "replayed_header_count": replayed,
            "distinct_appointment_ids_returned": len(appointment_ids),
            "instances_hit": sorted(instances),
            "no_duplicates": len(appointment_ids) == 1,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify concurrent retry idempotency.")
    parser.add_argument("--base-url", default="http://localhost:8080")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--retries", type=int, default=8)
    parser.add_argument("--output", type=Path, default=Path("reports/retries/retry_results.json"))
    args = parser.parse_args()

    result = asyncio.run(
        run_retry_test(
            base_url=args.base_url,
            email=args.email,
            password=args.password,
            concurrent_retries=args.retries,
        )
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
