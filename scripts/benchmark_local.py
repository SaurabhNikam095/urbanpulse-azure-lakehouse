"""Measure how fast the local pure-Python pipeline runs on this machine.

This is a LOCAL benchmark of the simulators, chaos injection, Bronze validation and Silver
processing. It is not an Azure benchmark and says nothing about cloud throughput or latency.
Each stage is run several times and the median time is reported.

Run from the repo root:  python -m scripts.benchmark_local
"""

from __future__ import annotations

import argparse
import os
import platform
import statistics
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from ingestion import bronze, silver
from scripts.local_fault_demo import STREAMS, DemoSettings, build_streams
from simulators.chaos import ChaosInjector

STAGES = ("generate", "chaos", "bronze", "silver")
INGESTED_AT = "2026-11-01T00:00:00+00:00"
DEFAULT_REPORT = Path("docs") / "evidence" / "benchmarks" / "local-benchmark.md"


@dataclass
class StageTiming:
    """Records handled by one stage and the median time across runs."""

    stage: str
    records: int
    median_seconds: float

    @property
    def records_per_second(self) -> float:
        return self.records / self.median_seconds if self.median_seconds > 0 else float("inf")


def run_once(settings: DemoSettings) -> dict[str, tuple[int, float]]:
    """Run every stage once and return (records, seconds) for each."""
    timings: dict[str, tuple[int, float]] = {}

    start = perf_counter()
    streams = build_streams(settings)
    timings["generate"] = (sum(len(v) for v in streams.values()), perf_counter() - start)

    injector = ChaosInjector(seed=settings.seed)
    start = perf_counter()
    noisy = {s: injector.inject(streams[s], s)[0] for s in STREAMS}
    timings["chaos"] = (sum(len(v) for v in noisy.values()), perf_counter() - start)

    start = perf_counter()
    parsed = {s: bronze.parse_events(noisy[s], s, f"{s}.bench", INGESTED_AT) for s in STREAMS}
    timings["bronze"] = (sum(len(v) for v in noisy.values()), perf_counter() - start)

    start = perf_counter()
    processed = {s: silver.process(parsed[s].good, s) for s in STREAMS}
    silver_records = sum(p.stats.input_count for p in processed.values())
    timings["silver"] = (silver_records, perf_counter() - start)
    return timings


def measure(settings: DemoSettings, repeats: int) -> list[StageTiming]:
    """Repeat the run and keep the median time per stage."""
    runs = [run_once(settings) for _ in range(repeats)]
    results = []
    for stage in STAGES:
        records = runs[0][stage][0]
        median = statistics.median(run[stage][1] for run in runs)
        results.append(StageTiming(stage, records, median))
    return results


def render_report(settings: DemoSettings, repeats: int, timings: list[StageTiming]) -> str:
    """Markdown report for this machine."""
    total_seconds = sum(t.median_seconds for t in timings)
    pipeline = [t for t in timings if t.stage in ("bronze", "silver")]
    pipeline_seconds = sum(t.median_seconds for t in pipeline)
    lines = [
        "# Local benchmark",
        "",
        "**Local run on a laptop, not an Azure benchmark.** Pure-Python simulators, chaos "
        "injection, Bronze validation (Avro) and Silver processing, one process.",
        "",
        f"- Run at (UTC): {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"- Machine: {platform.platform()}, {os.cpu_count()} logical CPUs, Python "
        f"{platform.python_version()}",
        f"- Settings: seed {settings.seed}, {settings.trips} trips, {settings.drivers} drivers, "
        f"{settings.ticks} GPS ticks; median of {repeats} runs",
        "",
        "| Stage | Records | Median seconds | Records per second |",
        "|---|---|---|---|",
    ]
    for t in timings:
        lines.append(
            f"| {t.stage} | {t.records} | {t.median_seconds:.3f} | {t.records_per_second:,.0f} |"
        )
    pipeline_records = pipeline[0].records
    lines += [
        "",
        f"Bronze plus Silver together: {pipeline_records / pipeline_seconds:,.0f} records per "
        f"second. All four stages: {total_seconds:.2f} seconds.",
        "",
        "These numbers describe single-process Python on this machine. They do not predict "
        "Event Hubs or Databricks throughput.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Local pipeline benchmark (not a cloud run)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trips", type=int, default=3000)
    parser.add_argument("--drivers", type=int, default=100)
    parser.add_argument("--ticks", type=int, default=60)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    settings = DemoSettings(args.seed, args.trips, args.drivers, args.ticks)
    report = render_report(settings, args.repeats, measure(settings, args.repeats))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"Report saved to {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
