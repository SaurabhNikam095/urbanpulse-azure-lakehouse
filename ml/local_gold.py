"""Build local Gold tables from synthetic demand, using the real Bronze and Silver code.

Flow: synthetic events -> chaos injection -> Bronze validation -> Silver (dedupe and
watermark) -> pandas tables -> CSV files for the model and for Power BI.

This is a LOCAL build on SYNTHETIC data. The tables are shaped like the dbt Gold layer
(dim_zone uses the same zone id rule) but are not produced by dbt.
Timestamps in the exported files are Pune local time (UTC+05:30).

Run from the repo root:  python -m ml.local_gold
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ingestion import bronze, silver
from ml.synthetic_demand import (
    WINDOWS_PER_DAY,
    DemandData,
    DemandSettings,
    generate,
)
from simulators.chaos import ChaosInjector, ChaosManifest
from simulators.payment_simulator import PaymentSimulator

STAMP = "2026-11-01T00:00:00+00:00"
LOCAL_OFFSET = pd.Timedelta(hours=5, minutes=30)
EVENT_ORDER = ["requested", "accepted", "started", "completed", "cancelled"]
DEFAULT_OUT = Path("data") / "local_gold"
DEFAULT_SUMMARY = Path("docs") / "evidence" / "local-gold" / "build-summary.md"
EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True)
class GoldSettings:
    """Settings for one local build."""

    demand: DemandSettings = DemandSettings()
    min_zone_requests: int = 200


@dataclass
class StreamCounts:
    """What happened to one stream on the way to Silver."""

    stream: str
    generated: int
    after_chaos: int
    injected_duplicates: int
    injected_late: int
    injected_bad: int
    quarantined: int
    silver: int
    late_stored: int
    duplicates_removed: int


def zone_id(lat: pd.Series, lng: pd.Series) -> pd.Series:
    """Same rule as the dbt macro: a 0.01-degree grid, like Z_18.53_73.85."""
    return "Z_" + lat.round(2).astype(str) + "_" + lng.round(2).astype(str)


def to_local(series: pd.Series) -> pd.Series:
    """UTC timestamps to Pune local time, with the time zone removed."""
    return (pd.to_datetime(series, utc=True, format="ISO8601") + LOCAL_OFFSET).dt.tz_localize(None)


def distance_km(lat1: pd.Series, lng1: pd.Series, lat2: pd.Series, lng2: pd.Series) -> pd.Series:
    """Great-circle distance in km, vectorised."""
    phi1, phi2 = np.radians(lat1), np.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = np.radians(lng2 - lng1)
    a = np.sin(d_phi / 2) ** 2 + np.cos(phi1) * np.cos(phi2) * np.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(a))


def run_pipeline(
    data: DemandData, seed: int
) -> tuple[dict[str, silver.SilverResult], dict[str, StreamCounts]]:
    """Chaos, then Bronze, then Silver, for the three streams."""
    payments = [p.to_dict() for p in PaymentSimulator(seed=seed).generate_payments(data.completed)]
    streams = {"trips": data.trips, "gps": data.gps, "payments": payments}
    injector = ChaosInjector(seed=seed)
    results: dict[str, silver.SilverResult] = {}
    counts: dict[str, StreamCounts] = {}
    for stream, events in streams.items():
        noisy, manifest = injector.inject(events, stream)
        parsed = bronze.parse_events(noisy, stream, f"{stream}.synthetic", STAMP)
        processed = silver.process(parsed.good, stream)
        results[stream] = processed
        counts[stream] = _counts(stream, len(events), manifest, parsed, processed)
    return results, counts


def _counts(
    stream: str,
    generated: int,
    manifest: ChaosManifest,
    parsed: bronze.BronzeResult,
    processed: silver.SilverResult,
) -> StreamCounts:
    return StreamCounts(
        stream=stream,
        generated=generated,
        after_chaos=manifest.output_count,
        injected_duplicates=manifest.duplicates,
        injected_late=manifest.late,
        injected_bad=manifest.bad,
        quarantined=len(parsed.quarantine),
        silver=processed.stats.silver,
        late_stored=processed.stats.late,
        duplicates_removed=processed.stats.duplicates,
    )


def build_fact_trips(trips: list[dict[str, object]]) -> tuple[pd.DataFrame, int]:
    """One row per trip. Returns the table and how many trips had no 'requested' event."""
    frame = pd.DataFrame(trips)
    frame["ts"] = to_local(frame["event_ts"])
    frame = frame.sort_values("ts")
    stamps = (
        frame.drop_duplicates(["trip_id", "event_type"])
        .set_index(["trip_id", "event_type"])["ts"]
        .unstack("event_type")
        .reindex(columns=EVENT_ORDER)
    )
    stamps.columns = [f"{name}_at" for name in EVENT_ORDER]
    attrs = frame.groupby("trip_id").agg(
        rider_id=("rider_id", "first"),
        driver_id=("driver_id", "first"),
        pickup_lat=("pickup_lat", "first"),
        pickup_lng=("pickup_lng", "first"),
        drop_lat=("drop_lat", "first"),
        drop_lng=("drop_lng", "first"),
        fare=("fare", "first"),
    )
    fact = attrs.join(stamps).reset_index()
    missing_request = int(fact["requested_at"].isna().sum())
    fact = fact[fact["requested_at"].notna()].copy()
    fact["status"] = np.select(
        [fact["completed_at"].notna(), fact["cancelled_at"].notna()],
        ["completed", "cancelled"],
        default="in_progress",
    )
    fact["pickup_zone_id"] = zone_id(fact["pickup_lat"], fact["pickup_lng"])
    fact["drop_zone_id"] = zone_id(fact["drop_lat"], fact["drop_lng"])
    fact["distance_km"] = distance_km(
        fact["pickup_lat"], fact["pickup_lng"], fact["drop_lat"], fact["drop_lng"]
    ).round(3)
    # Injected late events carry an older event time, so a step can appear to happen before
    # the previous one. Those trips are flagged and get no wait or duration value.
    fact["time_conflict"] = (
        (fact["accepted_at"] < fact["requested_at"])
        | (fact["started_at"] < fact["accepted_at"])
        | (fact["completed_at"] < fact["started_at"])
        | (fact["cancelled_at"] < fact["requested_at"])
    ).astype(int)
    wait = (fact["accepted_at"] - fact["requested_at"]).dt.total_seconds()
    fact["wait_seconds"] = wait.where(fact["time_conflict"] == 0).round(1)
    ride = (fact["completed_at"] - fact["started_at"]).dt.total_seconds() / 60
    fact["duration_min"] = ride.where(fact["time_conflict"] == 0).round(2)
    fact["fare"] = pd.to_numeric(fact["fare"]).round(2)
    return fact.sort_values("requested_at").reset_index(drop=True), missing_request


def build_dim_zone(fact_trips: pd.DataFrame) -> pd.DataFrame:
    """Every zone that appears as a pickup or drop point."""
    ids = pd.concat([fact_trips["pickup_zone_id"], fact_trips["drop_zone_id"]]).drop_duplicates()
    zones = pd.DataFrame({"zone_id": ids.sort_values().to_numpy()})
    zones["zone_lat"] = zones["zone_id"].str.split("_").str[1].astype(float)
    zones["zone_lng"] = zones["zone_id"].str.split("_").str[2].astype(float)
    return zones


def build_fact_payments(payments: list[dict[str, object]]) -> pd.DataFrame:
    """Payments without any phone number (no raw PII leaves this build)."""
    frame = pd.DataFrame(payments)
    frame["paid_at"] = to_local(frame["event_ts"])
    columns = ["payment_id", "trip_id", "rider_id", "method", "amount", "status", "paid_at"]
    return frame[columns].sort_values("paid_at").reset_index(drop=True)


def build_dim_date(start: pd.Timestamp, days: int) -> pd.DataFrame:
    """One row per simulated day."""
    dates = pd.date_range(start.normalize(), periods=days, freq="D")
    return pd.DataFrame(
        {
            "date": dates,
            "day_name": dates.day_name(),
            "is_weekend": (dates.day_of_week >= 5).astype(int),
        }
    )


def build_daily_marts(
    fact_trips: pd.DataFrame, fact_payments: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Daily revenue and cancellation mart, and a payment-method mart."""
    trips = fact_trips.assign(date=fact_trips["requested_at"].dt.normalize())
    trips["is_completed"] = (trips["status"] == "completed").astype(int)
    trips["is_cancelled"] = (trips["status"] == "cancelled").astype(int)
    trips["revenue"] = trips["fare"].where(trips["is_completed"] == 1, 0.0).fillna(0.0)
    daily = trips.groupby("date").agg(
        trips=("trip_id", "count"),
        completed_trips=("is_completed", "sum"),
        cancelled_trips=("is_cancelled", "sum"),
        gross_revenue=("revenue", "sum"),
    )
    decided = daily["completed_trips"] + daily["cancelled_trips"]
    daily["cancellation_rate"] = (daily["cancelled_trips"] / decided.where(decided > 0)).round(4)
    completed = daily["completed_trips"].where(daily["completed_trips"] > 0)
    daily["avg_fare"] = (daily["gross_revenue"] / completed).round(2)
    daily["gross_revenue"] = daily["gross_revenue"].round(2)

    pay = fact_payments.assign(date=fact_payments["paid_at"].dt.normalize())
    pay["is_success"] = (pay["status"] == "SUCCESS").astype(int)
    pay["amount_success"] = pay["amount"].where(pay["is_success"] == 1, 0.0)
    by_day = pay.groupby("date").agg(payments=("payment_id", "count"), ok=("is_success", "sum"))
    daily = daily.join(by_day)
    paid = daily["payments"].where(daily["payments"] > 0)
    daily["payment_success_rate"] = (daily["ok"] / paid).round(4)
    daily = daily.drop(columns=["ok"]).reset_index()

    methods = pay.groupby(["date", "method"]).agg(
        payments=("payment_id", "count"),
        successful=("is_success", "sum"),
        amount_successful=("amount_success", "sum"),
    )
    methods["success_rate"] = (methods["successful"] / methods["payments"]).round(4)
    methods["amount_successful"] = methods["amount_successful"].round(2)
    return daily, methods.reset_index()


def build_zone_demand(
    fact_trips: pd.DataFrame, gps: list[dict[str, object]], settings: GoldSettings
) -> pd.DataFrame:
    """Requests and idle drivers per zone and 15-minute window, for the active zones."""
    trips = fact_trips.assign(window_start=fact_trips["requested_at"].dt.floor("15min"))
    trips["completed"] = (trips["status"] == "completed").astype(int)
    trips["cancelled"] = (trips["status"] == "cancelled").astype(int)
    demand = trips.groupby(["pickup_zone_id", "window_start"]).agg(
        requests=("trip_id", "count"),
        completed=("completed", "sum"),
        cancelled=("cancelled", "sum"),
        avg_wait_seconds=("wait_seconds", "mean"),
    )
    demand.index = demand.index.set_names(["zone_id", "window_start"])

    pings = pd.DataFrame(gps)
    pings["ts"] = to_local(pings["event_ts"])
    pings["zone_id"] = zone_id(pings["lat"], pings["lng"])
    pings["window_start"] = pings["ts"].dt.floor("15min")
    pings["is_idle"] = (pings["status"] == "idle").astype(int)
    supply = pings.groupby(["zone_id", "window_start"]).agg(
        online_drivers=("driver_id", "count"), idle_supply=("is_idle", "sum")
    )

    totals = demand["requests"].groupby(level="zone_id").sum()
    active = sorted(totals[totals >= settings.min_zone_requests].index)
    first = pd.Timestamp(settings.demand.start_time.replace(tzinfo=None))
    windows = pd.date_range(first, periods=settings.demand.days * WINDOWS_PER_DAY, freq="15min")
    grid = pd.MultiIndex.from_product([active, windows], names=["zone_id", "window_start"])
    mart = pd.DataFrame(index=grid).join(demand).join(supply).reset_index()
    for column in ["requests", "completed", "cancelled", "online_drivers", "idle_supply"]:
        mart[column] = mart[column].fillna(0).astype(int)
    mart["avg_wait_seconds"] = mart["avg_wait_seconds"].round(1)
    mart["zone_lat"] = mart["zone_id"].str.split("_").str[1].astype(float)
    mart["zone_lng"] = mart["zone_id"].str.split("_").str[2].astype(float)
    return mart


def render_summary(
    settings: GoldSettings,
    counts: dict[str, StreamCounts],
    tables: dict[str, int],
    missing: int,
    conflicts: int,
    orphans: int,
) -> str:
    """Markdown summary of one build."""
    d = settings.demand
    lines = [
        "# Local Gold build summary",
        "",
        "**Local build on synthetic data, not a cloud run.** The demand pattern is an assumption "
        "written for this project.",
        "",
        f"- Settings: seed {d.seed}, {d.days} days, about {d.requests_per_day} requests a day, "
        f"{d.drivers} drivers, {d.riders} riders",
        f"- Active zones need at least {settings.min_zone_requests} requests in total",
        f"- Trips dropped because their 'requested' event was stored as late: {missing}",
        f"- Trips flagged with an event time earlier than the previous step (injected late "
        f"events): {conflicts}",
        f"- Payments whose trip is not in fact_trips (the trip's 'requested' event was dropped): "
        f"{orphans}",
        "",
        "## What Bronze and Silver did",
        "",
        "| Stream | Generated | After chaos | Injected duplicates | Injected late | Injected bad | "
        "Quarantined | Silver | Late stored | Duplicates removed |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for c in counts.values():
        lines.append(
            f"| {c.stream} | {c.generated} | {c.after_chaos} | {c.injected_duplicates} | "
            f"{c.injected_late} | {c.injected_bad} | {c.quarantined} | {c.silver} | "
            f"{c.late_stored} | {c.duplicates_removed} |"
        )
    lines += ["", "## Tables written", "", "| Table | Rows |", "|---|---|"]
    lines += [f"| {name} | {rows} |" for name, rows in tables.items()]
    lines += ["", "No phone numbers or emails are written to any table.", ""]
    return "\n".join(lines)


def build(settings: GoldSettings, out_dir: Path) -> tuple[dict[str, pd.DataFrame], str]:
    """Run the whole local build, write the CSV files, and return the tables and summary."""
    data = generate(settings.demand)
    results, counts = run_pipeline(data, settings.demand.seed)

    fact_trips, missing = build_fact_trips(results["trips"].silver)
    fact_payments = build_fact_payments(results["payments"].silver)
    daily, methods = build_daily_marts(fact_trips, fact_payments)
    first_day = pd.Timestamp(settings.demand.start_time.replace(tzinfo=None))
    tables = {
        "dim_zone": build_dim_zone(fact_trips),
        "dim_date": build_dim_date(first_day, settings.demand.days),
        "fact_trips": fact_trips,
        "fact_payments": fact_payments,
        "mart_daily_revenue": daily,
        "mart_payment_methods": methods,
        "mart_zone_demand_15min": build_zone_demand(fact_trips, results["gps"].silver, settings),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, table in tables.items():
        table.to_csv(out_dir / f"{name}.csv", index=False, lineterminator="\n")
    conflicts = int(fact_trips["time_conflict"].sum())
    orphans = int((~fact_payments["trip_id"].isin(fact_trips["trip_id"])).sum())
    summary = render_summary(
        settings, counts, {n: len(t) for n, t in tables.items()}, missing, conflicts, orphans
    )
    (out_dir / "build_summary.json").write_text(
        json.dumps({"settings": str(settings), "counts": [asdict(c) for c in counts.values()]}),
        encoding="utf-8",
    )
    return tables, summary


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Build local Gold tables (synthetic data)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--days", type=int, default=14)
    parser.add_argument("--requests-per-day", type=int, default=6000)
    parser.add_argument("--drivers", type=int, default=400)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    args = parser.parse_args(argv)

    demand = DemandSettings(
        seed=args.seed,
        days=args.days,
        requests_per_day=args.requests_per_day,
        drivers=args.drivers,
    )
    tables, summary = build(GoldSettings(demand=demand), args.out)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(summary, encoding="utf-8", newline="\n")
    print(summary)
    print(f"Tables written to {args.out}; summary saved to {args.summary}")
    return 0 if len(tables["fact_trips"]) > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
