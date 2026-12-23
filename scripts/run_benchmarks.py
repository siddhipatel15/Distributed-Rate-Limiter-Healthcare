"""Reproducible benchmark runner metadata recorder and Locust launcher helper."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import subprocess
from pathlib import Path


def collect_metadata(
    label: str, rate_limit_enabled: str, users: int, spawn_rate: int, run_time: str
) -> dict:
    return {
        "label": label,
        "timestamp_utc": dt.datetime.now(dt.UTC).isoformat(),
        "rate_limit_enabled": rate_limit_enabled,
        "users": users,
        "spawn_rate": spawn_rate,
        "run_time": run_time,
        "os": platform.platform(),
        "python": platform.python_version(),
        "processor": platform.processor(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run a headless Locust benchmark and record metadata."
    )
    parser.add_argument("--host", default="http://localhost:8080")
    parser.add_argument("--mode", choices=["baseline", "rate_limited"], required=True)
    parser.add_argument("--scenario", choices=["normal", "overload"], default="normal")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--spawn-rate", type=int, default=5)
    parser.add_argument("--run-time", default="30s")
    parser.add_argument("--out-dir", type=Path, default=None)
    args = parser.parse_args()

    out_dir = args.out_dir or Path("reports") / args.mode
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / f"{args.scenario}"

    meta = collect_metadata(
        f"{args.mode}_{args.scenario}",
        "false" if args.mode == "baseline" else "true",
        args.users,
        args.spawn_rate,
        args.run_time,
    )
    (out_dir / f"{args.scenario}_metadata.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8"
    )

    cmd = [
        "locust",
        "-f",
        "load_tests/locustfile.py",
        "--headless",
        "--host",
        args.host,
        "-u",
        str(args.users),
        "-r",
        str(args.spawn_rate),
        "-t",
        args.run_time,
        "--csv",
        str(prefix),
        "--html",
        str(prefix) + "_report.html",
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
