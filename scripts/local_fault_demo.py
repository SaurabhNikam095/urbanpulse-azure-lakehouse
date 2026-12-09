"""Local fault demo: chaos goes in, a reconciliation comes out.

Runs on a laptop with the pure-Python Bronze and Silver code. It is NOT a cloud run,
and everything it writes is labelled "local".

It does three things:
1. Baseline: inject duplicates, late events and bad records, write raw files, run Bronze
   and Silver, and reconcile every count against the chaos manifest.
2. Deliberate bug: break the trips dedupe key and show that the reconciliation fails.
3. Replay: fix the bug, run again from the same untouched raw files, and show that the
   counts match the baseline.

Run from the repo root:  python -m scripts.local_fault_demo
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ingestion import bronze, silver
from simulators.chaos import ChaosInjector, ChaosManifest
from simulators.gps_simulator import GPSSimulator
from simulators.payment_simulator import PaymentSimulator
from simulators.trip_simulator import TripSimulator

STREAMS = ("trips", "gps", "payments")
INGESTED_AT = "2026-11-01T00:00:00+00:00"
START_TIME = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)
TRIP_TYPES = {"requested", "accepted", "started", "completed", "cancelled"}
GPS_STATUSES = {"idle", "busy"}
PAYMENT_METHODS = {"UPI", "CARD", "CASH", "WALLET"}
DEFAULT_WORK_DIR = Path("data") / "local_demo"
DEFAULT_REPORT = Path("docs") / "evidence" / "local-demo" / "fault-demo-report.md"


@dataclass(frozen=True)
class DemoSettings:
    """Size and seed of one demo run."""

    seed: int = 42
    trips: int = 1000
    drivers: int = 50
    ticks: int = 40


@dataclass
class StreamOutcome:
    """Counts for one stream after Bronze and Silver, next to what chaos injected."""

    stream: str
    raw_count: int
    quarantined: int
    silver: int
    late: int
    duplicates: int
    injected_duplicates: int
    injected_late: int
    injected_bad: int
    bad_injected_by_kind: dict[str, int]
    bad_detected_by_kind: dict[str, int]
    bad_slipped_by_kind: dict[str, int]
    quarantine_reasons: dict[str, int]

    @property
    def conserved(self) -> bool:
        """Every raw record ended up in exactly one place."""
        return self.raw_count == self.quarantined + self.silver + self.late + self.duplicates

    @property
    def duplicates_match(self) -> bool:
        """Duplicates removed equal duplicates injected."""
        return self.duplicates == self.injected_duplicates

    @property
    def late_within_injected(self) -> bool:
        """Late records stored cannot exceed late records injected."""
        return self.late <= self.injected_late

    @property
    def all_bad_caught(self) -> bool:
        """Every injected bad record was quarantined and none slipped through."""
        return self.quarantined == self.injected_bad and not self.bad_slipped_by_kind

    @property
    def core_checks_pass(self) -> bool:
        """The three checks that must always hold."""
        return self.conserved and self.duplicates_match and self.late_within_injected

    def signature(self) -> tuple[int, ...]:
        """The counts used to compare two runs."""
        return (self.raw_count, self.quarantined, self.silver, self.late, self.duplicates)


@dataclass
class DemoResult:
    """Outcomes of the three phases and the raw-file fingerprints."""

    settings: DemoSettings
    baseline: dict[str, StreamOutcome]
    buggy: dict[str, StreamOutcome]
    replay: dict[str, StreamOutcome]
    hashes_before: dict[str, str]
    hashes_after: dict[str, str]
    run_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))

    @property
    def baseline_ok(self) -> bool:
        return all(o.core_checks_pass for o in self.baseline.values())

    @property
    def bug_detected(self) -> bool:
        """The deliberate bug must make at least one core check fail."""
        return any(not o.core_checks_pass for o in self.buggy.values())

    @property
    def replay_matches(self) -> bool:
        return all(self.replay[s].signature() == self.baseline[s].signature() for s in STREAMS)

    @property
    def raw_untouched(self) -> bool:
        return self.hashes_before == self.hashes_after

    @property
    def ok(self) -> bool:
        return self.baseline_ok and self.bug_detected and self.replay_matches and self.raw_untouched


def classify_bad(record: object, stream: str) -> str | None:
    """Return the kind of damage a record shows, or None if it looks valid."""
    if not isinstance(record, dict):
        return "other"
    if stream == "trips":
        lat, lng = record.get("pickup_lat"), record.get("pickup_lng")
        if lat is None or lng is None:
            return "null_coordinates"
        if abs(lat) > 90:
            return "invalid_latitude"
        fare = record.get("fare")
        if fare is not None and fare < 0:
            return "negative_fare"
        if record.get("event_type") not in TRIP_TYPES:
            return "unknown_event_type"
    elif stream == "gps":
        lat, lng = record.get("lat"), record.get("lng")
        if lat is None or lng is None:
            return "null_coordinates"
        if abs(lat) > 90:
            return "invalid_latitude"
        if record.get("speed_kmph", 0) < 0:
            return "negative_speed"
        if record.get("status") not in GPS_STATUSES:
            return "unknown_status"
    else:
        if record.get("amount", 0) < 0:
            return "negative_amount"
        if record.get("method") not in PAYMENT_METHODS:
            return "unknown_method"
        if record.get("trip_id") is None:
            return "missing_trip_id"
    return None


def build_streams(settings: DemoSettings) -> dict[str, list[dict[str, object]]]:
    """Generate clean events for the three streams from the real simulators."""
    trips = TripSimulator(seed=settings.seed, start_time=START_TIME).generate_events(settings.trips)
    gps = GPSSimulator(
        seed=settings.seed, num_drivers=settings.drivers, start_time=START_TIME
    ).generate_pings(settings.ticks)
    payments = PaymentSimulator(seed=settings.seed).generate_payments(trips)
    return {
        "trips": [event.to_dict() for event in trips],
        "gps": [event.to_dict() for event in gps],
        "payments": [event.to_dict() for event in payments],
    }


def file_hash(path: Path) -> str:
    """SHA-256 of a file, used to prove the raw input never changes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(
    stream: str,
    manifest: ChaosManifest,
    parsed: bronze.BronzeResult,
    processed: silver.SilverResult,
) -> StreamOutcome:
    """Compare what the pipeline did with what chaos injected."""
    detected: Counter[str] = Counter()
    for entry in parsed.quarantine:
        detected[classify_bad(entry["record"], stream) or "other"] += 1
    slipped: Counter[str] = Counter()
    for record in [*processed.silver, *processed.late_arrivals]:
        kind = classify_bad(record, stream)
        if kind is not None:
            slipped[kind] += 1
    reasons = Counter(str(entry["_error_reason"]).split(":", 1)[0] for entry in parsed.quarantine)
    stats = processed.stats
    return StreamOutcome(
        stream=stream,
        raw_count=manifest.output_count,
        quarantined=len(parsed.quarantine),
        silver=stats.silver,
        late=stats.late,
        duplicates=stats.duplicates,
        injected_duplicates=manifest.duplicates,
        injected_late=manifest.late,
        injected_bad=manifest.bad,
        bad_injected_by_kind=dict(manifest.bad_by_kind),
        bad_detected_by_kind=dict(detected),
        bad_slipped_by_kind=dict(slipped),
        quarantine_reasons=dict(reasons),
    )


def run_pipeline(work_dir: Path, manifests: dict[str, ChaosManifest]) -> dict[str, StreamOutcome]:
    """Read the raw files, run Bronze and Silver, and summarize each stream."""
    outcomes = {}
    for stream in STREAMS:
        parsed = bronze.parse_jsonl(work_dir / f"{stream}.jsonl", stream, INGESTED_AT)
        processed = silver.process(parsed.good, stream)
        outcomes[stream] = summarize(stream, manifests[stream], parsed, processed)
    return outcomes


@contextmanager
def buggy_trips_dedupe() -> Iterator[None]:
    """Temporarily break the trips dedupe key (forget event_type), then restore it."""
    original = silver._dedupe_key

    def buggy(record: dict[str, object], stream: str, moment: datetime) -> tuple[object, ...]:
        if stream == "trips":
            return (record["trip_id"],)
        return original(record, stream, moment)

    silver._dedupe_key = buggy
    try:
        yield
    finally:
        silver._dedupe_key = original


def run_demo(settings: DemoSettings, work_dir: Path) -> DemoResult:
    """Run baseline, deliberate bug and replay, all from the same raw files."""
    injector = ChaosInjector(seed=settings.seed)
    manifests: dict[str, ChaosManifest] = {}
    for stream, events in build_streams(settings).items():
        noisy, manifests[stream] = injector.inject(events, stream)
        bronze.write_jsonl(work_dir / f"{stream}.jsonl", noisy)

    hashes_before = {s: file_hash(work_dir / f"{s}.jsonl") for s in STREAMS}
    baseline = run_pipeline(work_dir, manifests)
    with buggy_trips_dedupe():
        buggy = run_pipeline(work_dir, manifests)
    replay = run_pipeline(work_dir, manifests)
    hashes_after = {s: file_hash(work_dir / f"{s}.jsonl") for s in STREAMS}
    return DemoResult(settings, baseline, buggy, replay, hashes_before, hashes_after)


def _yes(flag: bool) -> str:
    return "yes" if flag else "NO"


def _phase_table(outcomes: dict[str, StreamOutcome]) -> list[str]:
    lines = [
        "| Stream | Raw | Quarantined | Silver | Late stored | Duplicates removed | "
        "Injected duplicates | Injected late | Conserved | Duplicates match |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in STREAMS:
        o = outcomes[s]
        lines.append(
            f"| {s} | {o.raw_count} | {o.quarantined} | {o.silver} | {o.late} | {o.duplicates} | "
            f"{o.injected_duplicates} | {o.injected_late} | {_yes(o.conserved)} | "
            f"{_yes(o.duplicates_match)} |"
        )
    return lines


def _bad_table(outcomes: dict[str, StreamOutcome]) -> list[str]:
    lines = [
        "| Stream | Bad kind | Injected | Quarantined | Slipped into Silver |",
        "|---|---|---|---|---|",
    ]
    for s in STREAMS:
        o = outcomes[s]
        kinds = sorted(
            set(o.bad_injected_by_kind) | set(o.bad_detected_by_kind) | set(o.bad_slipped_by_kind)
        )
        for kind in kinds:
            lines.append(
                f"| {s} | {kind} | {o.bad_injected_by_kind.get(kind, 0)} | "
                f"{o.bad_detected_by_kind.get(kind, 0)} | {o.bad_slipped_by_kind.get(kind, 0)} |"
            )
    return lines


def render_report(result: DemoResult) -> str:
    """Build the Markdown report for this run."""
    s = result.settings
    lines = [
        "# Local fault demo report",
        "",
        "**Local run, not a cloud run.** Pure-Python Bronze and Silver code on a laptop.",
        "",
        f"- Run at (UTC): {result.run_at}",
        f"- Settings: seed {s.seed}, {s.trips} trips, {s.drivers} drivers, {s.ticks} GPS ticks",
        f"- Allowed lateness (watermark): {silver.DEFAULT_ALLOWED_LATENESS_SECONDS:.0f} seconds",
        "",
        "## 1. Baseline reconciliation",
        "",
        "Raw = Quarantined + Silver + Late stored + Duplicates removed.",
        "",
        *_phase_table(result.baseline),
        "",
        "Late stored is smaller than injected late, because delays of 60 to 300 seconds stay "
        "inside the 300-second watermark and only longer delays are stored as late.",
        "",
        "## 2. Bad records: injected vs quarantined",
        "",
        *_bad_table(result.baseline),
        "",
        f"All injected bad records quarantined and none slipped through: "
        f"{', '.join(f'{x} {_yes(result.baseline[x].all_bad_caught)}' for x in STREAMS)}.",
        "",
        "## 3. Deliberate bug",
        "",
        "The trips dedupe key was changed to ignore `event_type`, so different events of the same "
        "trip look like duplicates.",
        "",
        *_phase_table(result.buggy),
        "",
        f"Bug detected by the reconciliation: {_yes(result.bug_detected)}.",
        "",
        "## 4. Replay from the same raw files",
        "",
        "The bug was removed and Bronze and Silver were re-run from the same raw files.",
        "",
        *_phase_table(result.replay),
        "",
        f"- Counts match the baseline: {_yes(result.replay_matches)}",
        f"- Raw files unchanged (SHA-256 before and after): {_yes(result.raw_untouched)}",
        "",
        f"**Overall: {'PASS' if result.ok else 'FAIL'}**",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Run the demo, print the report, save it, and return the exit code."""
    parser = argparse.ArgumentParser(description="Local fault demo (not a cloud run)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trips", type=int, default=1000)
    parser.add_argument("--drivers", type=int, default=50)
    parser.add_argument("--ticks", type=int, default=40)
    parser.add_argument("--work-dir", type=Path, default=DEFAULT_WORK_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    settings = DemoSettings(args.seed, args.trips, args.drivers, args.ticks)
    result = run_demo(settings, args.work_dir)
    report = render_report(result)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8", newline="\n")
    print(report)
    print(f"Report saved to {args.report}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
