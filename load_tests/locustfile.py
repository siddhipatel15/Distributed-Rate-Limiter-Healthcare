"""Locust load-test definitions for Healthcare Distributed Rate Limiter.

Separates intentional HTTP 429 throttling metrics from unexpected 5xx failures
and tracks instance distribution across `api-1` and `api-2`.
"""

from __future__ import annotations

import os
import random
from collections import Counter

from locust import HttpUser, between, events, task

INSTANCE_COUNTS: Counter[str] = Counter()
STATUS_COUNTS: Counter[int] = Counter()


@events.request.add_listener
def on_request(
    request_type, name, response_time, response_length, response, context, exception, **kwargs
):
    if response is not None:
        STATUS_COUNTS[response.status_code] += 1
        inst = response.headers.get("X-Instance-ID")
        if inst:
            INSTANCE_COUNTS[inst] += 1


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    print("\n=== Benchmark Status Breakdown ===")
    for status, count in sorted(STATUS_COUNTS.items()):
        print(f"  HTTP {status}: {count}")
    if INSTANCE_COUNTS:
        print("=== Instance Distribution ===")
        for inst, count in sorted(INSTANCE_COUNTS.items()):
            print(f"  {inst}: {count}")


class HealthcarePublicUser(HttpUser):
    """Simulates patients browsing clinics and doctors across clinic chain APIs."""

    wait_time = between(
        float(os.getenv("LOCUST_WAIT_MIN", "0.05")),
        float(os.getenv("LOCUST_WAIT_MAX", "0.25")),
    )

    @task(3)
    def list_clinics(self):
        with self.client.get(
            "/api/v1/clinics", name="GET /api/v1/clinics", catch_response=True
        ) as resp:
            if resp.status_code in (200, 429):
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(5)
    def list_doctors(self):
        city = random.choice(["Ahmedabad", ""])
        path = "/api/v1/doctors" if not city else "/api/v1/doctors?specialization=Cardiology"
        with self.client.get(path, name="GET /api/v1/doctors", catch_response=True) as resp:
            if resp.status_code in (200, 429):
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(1)
    def health_check(self):
        with self.client.get("/health", name="GET /health", catch_response=True) as resp:
            if resp.status_code == 200:
                resp.success()
            else:
                resp.failure(f"Unexpected status {resp.status_code}")
