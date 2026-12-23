"""Shared load-test configuration and admission-bound helpers."""

from __future__ import annotations

import math


def expected_max_admissions(
    *, initial_capacity: float, refill_rate_per_sec: float, elapsed_seconds: float
) -> int:
    """Compute theoretical token bucket admission bound over an elapsed interval."""
    return int(math.floor(initial_capacity + (refill_rate_per_sec * max(0.0, elapsed_seconds))))
