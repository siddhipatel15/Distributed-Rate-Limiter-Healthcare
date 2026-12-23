"""Compare baseline vs rate-limited benchmark outputs and generate real charts."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def read_locust_stats(stats_csv: Path) -> dict[str, Any]:
    """Read the Aggregated row from Locust's *_stats.csv."""
    with stats_csv.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("Name") == "Aggregated":
                return {
                    "request_count": int(float(row["Request Count"])),
                    "failure_count": int(float(row["Failure Count"])),
                    "median_ms": float(row["Median Response Time"]),
                    "avg_ms": float(row["Average Response Time"]),
                    "min_ms": float(row["Min Response Time"]),
                    "max_ms": float(row["Max Response Time"]),
                    "p95_ms": float(row["95%"]),
                    "p99_ms": float(row["99%"]),
                    "rps": float(row["Requests/s"]),
                }
    raise ValueError(f"No Aggregated row found in {stats_csv}")


def pct_diff(baseline: float, limited: float) -> str:
    if baseline == 0:
        return "N/A (baseline=0)"
    delta = ((limited - baseline) / baseline) * 100.0
    sign = "+" if delta >= 0 else ""
    return f"{sign}{delta:.1f}%"


def generate_comparison_chart(
    baseline: dict[str, Any], limited: dict[str, Any], output_dir: Path, title_suffix: str
) -> Path:
    metrics = ["avg_ms", "median_ms", "p95_ms", "p99_ms"]
    labels = ["Average", "Median", "P95", "P99"]
    b_vals = [baseline[m] for m in metrics]
    l_vals = [limited[m] for m in metrics]

    x = range(len(labels))
    width = 0.36
    fig, ax = plt.subplots(figsize=(8, 4.8))
    b_bars = ax.bar(
        [i - width / 2 for i in x], b_vals, width, label="Baseline (RL Off)", color="#4C78A8"
    )
    l_bars = ax.bar(
        [i + width / 2 for i in x], l_vals, width, label="Rate Limited (RL On)", color="#F58518"
    )

    ax.set_ylabel("Latency (ms)")
    ax.set_title(f"Latency Comparison — {title_suffix}")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.legend()
    ax.grid(axis="y", linestyle="--", alpha=0.4)

    for bars in (b_bars, l_bars):
        for bar in bars:
            h = bar.get_height()
            ax.annotate(
                f"{h:.1f}",
                xy=(bar.get_x() + bar.get_width() / 2, h),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=8,
            )

    fig.tight_layout()
    chart_path = output_dir / f"latency_comparison_{title_suffix.lower().replace(' ', '_')}.png"
    fig.savefig(chart_path, dpi=150)
    plt.close(fig)
    return chart_path


def generate_throughput_chart(
    baseline: dict[str, Any], limited: dict[str, Any], output_dir: Path, title_suffix: str
) -> Path:
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    labels = ["Baseline (RL Off)", "Rate Limited (RL On)"]
    values = [baseline["rps"], limited["rps"]]
    bars = ax.bar(labels, values, color=["#4C78A8", "#F58518"], width=0.5)
    ax.set_ylabel("Requests / second")
    ax.set_title(f"Throughput Comparison — {title_suffix}")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    for bar in bars:
        h = bar.get_height()
        ax.annotate(
            f"{h:.1f} RPS",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=9,
        )
    fig.tight_layout()
    chart_path = output_dir / f"throughput_comparison_{title_suffix.lower().replace(' ', '_')}.png"
    fig.savefig(chart_path, dpi=150)
    plt.close(fig)
    return chart_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare baseline and rate-limited Locust CSVs.")
    parser.add_argument("--baseline-csv", type=Path, required=True)
    parser.add_argument("--limited-csv", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("reports/comparison"))
    parser.add_argument("--label", type=str, default="Workload")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    base = read_locust_stats(args.baseline_csv)
    lim = read_locust_stats(args.limited_csv)

    summary = {
        "label": args.label,
        "baseline": base,
        "rate_limited": lim,
        "differences": {
            "request_count": pct_diff(base["request_count"], lim["request_count"]),
            "failure_count": pct_diff(base["failure_count"], lim["failure_count"]),
            "rps": pct_diff(base["rps"], lim["rps"]),
            "avg_ms": pct_diff(base["avg_ms"], lim["avg_ms"]),
            "median_ms": pct_diff(base["median_ms"], lim["median_ms"]),
            "p95_ms": pct_diff(base["p95_ms"], lim["p95_ms"]),
            "p99_ms": pct_diff(base["p99_ms"], lim["p99_ms"]),
        },
    }
    summary_path = args.output_dir / f"summary_{args.label.lower().replace(' ', '_')}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    lat_chart = generate_comparison_chart(base, lim, args.output_dir, args.label)
    rps_chart = generate_throughput_chart(base, lim, args.output_dir, args.label)
    print(f"Wrote {summary_path}, {lat_chart}, {rps_chart}")


if __name__ == "__main__":
    main()
