"""Synthetic Pune demand pattern for the local Gold tables and the surge model.

The simulators in simulators/ place trips at random, so there is nothing to learn from
them. This module writes a documented demand pattern on top of the same event shapes:

- demand rises at the morning and evening rush hours and differs on weekends,
- requests concentrate around approximate Pune hotspots,
- on most days one hotspot has a 90-minute burst (an event or rain shower),
- driver supply comes from the real GPS simulator, with fewer drivers online at night.

Everything here is SYNTHETIC. The pattern is an assumption written for this project,
not a measurement of real Pune traffic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from simulators.gps_simulator import GPSSimulator
from simulators.models import EventType, TripEvent
from simulators.trip_simulator import LAT_RANGE, LNG_RANGE, calculate_fare, haversine_km

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_START = datetime(2026, 11, 2, 0, 0, tzinfo=IST)  # a Monday, Pune local time
WINDOW_SECONDS = 900
WINDOWS_PER_DAY = 96
MIN_TRIP_KM = 0.5
HOTSPOT_SIGMA_DEG = 0.011
BACKGROUND_SHARE = 0.2
# Occasional bursts (an event or a rain shower): one hotspot gets much more demand for 90 minutes.
BURST_PROBABILITY = 0.7  # chance of one burst on a given day
BURST_WINDOWS = 6
BURST_FIRST_WINDOW = 48  # 12:00
BURST_LAST_WINDOW = 80  # 20:00
BURST_HOTSPOT_BOOST = 8.0
BURST_VOLUME_BOOST = 1.2

# Relative demand by hour of day (Pune local time).
# fmt: off
WEEKDAY_PROFILE = (
    0.25, 0.18, 0.15, 0.15, 0.20, 0.40, 0.80, 1.50, 2.00, 1.70, 1.20, 1.10,
    1.20, 1.10, 1.00, 1.10, 1.40, 2.00, 2.30, 1.90, 1.40, 1.00, 0.70, 0.40,
)
WEEKEND_PROFILE = (
    0.45, 0.30, 0.20, 0.15, 0.15, 0.25, 0.40, 0.60, 0.90, 1.20, 1.40, 1.50,
    1.50, 1.40, 1.30, 1.40, 1.50, 1.70, 1.90, 2.00, 1.80, 1.40, 1.00, 0.70,
)
# Share of drivers that are online at each hour.
ONLINE_SHARE = (
    0.25, 0.20, 0.15, 0.15, 0.20, 0.35, 0.55, 0.75, 0.85, 0.80, 0.70, 0.65,
    0.65, 0.65, 0.65, 0.70, 0.80, 0.90, 0.90, 0.85, 0.75, 0.60, 0.45, 0.30,
)
# fmt: on


@dataclass(frozen=True)
class Hotspot:
    """An approximate Pune area where requests concentrate (locations are approximate)."""

    name: str
    lat: float
    lng: float
    weight: float
    kind: str  # office, residential, transit or leisure


HOTSPOTS = (
    Hotspot("Shivajinagar", 18.5308, 73.8475, 1.3, "office"),
    Hotspot("Koregaon Park", 18.5362, 73.8940, 1.2, "leisure"),
    Hotspot("Viman Nagar", 18.5679, 73.9143, 1.0, "office"),
    Hotspot("Kharadi", 18.5513, 73.9400, 0.9, "office"),
    Hotspot("Baner", 18.5590, 73.7868, 0.9, "office"),
    Hotspot("Kothrud", 18.5074, 73.8077, 1.0, "residential"),
    Hotspot("Pune Station", 18.5286, 73.8742, 1.3, "transit"),
    Hotspot("Swargate", 18.5018, 73.8636, 1.1, "transit"),
    Hotspot("Hadapsar", 18.5089, 73.9259, 0.8, "residential"),
)


@dataclass(frozen=True)
class DemandSettings:
    """Size and seed of one synthetic dataset."""

    seed: int = 42
    days: int = 14
    requests_per_day: int = 6000
    drivers: int = 400
    riders: int = 1000
    cancel_rate: float = 0.12
    start_time: datetime = DEFAULT_START


@dataclass
class DemandData:
    """Raw synthetic events as dictionaries, plus the completed trips for payments."""

    trips: list[dict[str, object]] = field(default_factory=list)
    completed: list[TripEvent] = field(default_factory=list)
    gps: list[dict[str, object]] = field(default_factory=list)


def kind_multiplier(kind: str, hour: int, weekend: bool) -> float:
    """How much a type of hotspot is boosted at this hour."""
    if kind == "office":
        return 0.6 if weekend else (1.8 if hour in (8, 9, 10, 17, 18, 19) else 1.0)
    if kind == "residential":
        return 1.2 if weekend else (1.6 if hour in (7, 8, 9, 18, 19, 20) else 1.0)
    if kind == "transit":
        return 1.3 if hour in (6, 7, 8, 9, 17, 18, 19, 20) else 1.0
    return 1.8 if (hour >= 19 or weekend) else 0.9


def mixture(hour: int, weekend: bool, burst: int | None = None) -> np.ndarray:
    """Probability of each hotspot (last entry is the uniform background).

    burst is the index of a hotspot that is in a demand burst right now, if any.
    """
    weights = np.array([h.weight * kind_multiplier(h.kind, hour, weekend) for h in HOTSPOTS])
    if burst is not None:
        weights[burst] *= BURST_HOTSPOT_BOOST
    weights = weights / weights.sum() * (1 - BACKGROUND_SHARE)
    return np.append(weights, BACKGROUND_SHARE)


def _clip(value: float, bounds: tuple[float, float]) -> float:
    return min(max(float(value), bounds[0]), bounds[1])


def sample_point(rng: np.random.Generator, probs: np.ndarray) -> tuple[float, float]:
    """Draw one location from the hotspot mixture."""
    index = int(rng.choice(len(probs), p=probs))
    if index == len(HOTSPOTS):
        lat = rng.uniform(*LAT_RANGE)
        lng = rng.uniform(*LNG_RANGE)
    else:
        spot = HOTSPOTS[index]
        lat = rng.normal(spot.lat, HOTSPOT_SIGMA_DEG)
        lng = rng.normal(spot.lng, HOTSPOT_SIGMA_DEG)
    return round(_clip(lat, LAT_RANGE), 6), round(_clip(lng, LNG_RANGE), 6)


def _event(
    trip_id: str,
    kind: EventType,
    rider_id: str,
    driver_id: str | None,
    pickup: tuple[float, float],
    drop: tuple[float, float],
    fare: float | None,
    moment: datetime,
) -> dict[str, object]:
    return {
        "trip_id": trip_id,
        "event_type": kind.value,
        "rider_id": rider_id,
        "driver_id": driver_id,
        "pickup_lat": pickup[0],
        "pickup_lng": pickup[1],
        "drop_lat": drop[0],
        "drop_lng": drop[1],
        "fare": fare,
        "event_ts": moment.isoformat(),
    }


def _lifecycle(
    rng: np.random.Generator,
    settings: DemandSettings,
    number: int,
    requested_at: datetime,
    pickup_probs: np.ndarray,
    drop_probs: np.ndarray,
) -> tuple[list[tuple[datetime, dict[str, object]]], TripEvent | None]:
    """One trip: requested, then accepted and started and completed, or cancelled."""
    trip_id = f"TRP-ML-{number:08d}"
    rider_id = f"RDR-{int(rng.integers(1, settings.riders + 1)):05d}"
    pickup = sample_point(rng, pickup_probs)
    for _ in range(20):
        drop = sample_point(rng, drop_probs)
        distance = haversine_km(*pickup, *drop)
        if distance >= MIN_TRIP_KM:
            break
    else:
        drop = (pickup[0], round(min(pickup[1] + 0.01, LNG_RANGE[1]), 6))
        distance = haversine_km(*pickup, *drop)

    def make(kind: EventType, moment: datetime, driver: str | None, fare: float | None = None):
        return moment, _event(trip_id, kind, rider_id, driver, pickup, drop, fare, moment)

    events = [make(EventType.REQUESTED, requested_at, None)]
    cancelled = rng.random() < settings.cancel_rate
    after_accept = cancelled and rng.random() < 0.5
    if cancelled and not after_accept:
        events.append(make(EventType.CANCELLED, requested_at + _seconds(rng, 10, 120), None))
        return events, None

    driver = f"DRV-{int(rng.integers(1, settings.drivers + 1)):04d}"
    accepted_at = requested_at + _seconds(rng, 5, 60)
    events.append(make(EventType.ACCEPTED, accepted_at, driver))
    if after_accept:
        events.append(make(EventType.CANCELLED, accepted_at + _seconds(rng, 10, 180), driver))
        return events, None

    started_at = accepted_at + _seconds(rng, 60, 300)
    events.append(make(EventType.STARTED, started_at, driver))
    duration_min = distance / float(rng.uniform(15, 30)) * 60
    completed_at = started_at + timedelta(minutes=duration_min)
    fare = calculate_fare(distance, duration_min)
    events.append(make(EventType.COMPLETED, completed_at, driver, fare))
    completed = TripEvent(
        trip_id=trip_id,
        event_type=EventType.COMPLETED,
        rider_id=rider_id,
        driver_id=driver,
        pickup_lat=pickup[0],
        pickup_lng=pickup[1],
        drop_lat=drop[0],
        drop_lng=drop[1],
        fare=fare,
        event_ts=completed_at,
    )
    return events, completed


def _seconds(rng: np.random.Generator, low: float, high: float) -> timedelta:
    return timedelta(seconds=float(rng.uniform(low, high)))


def generate_trips(settings: DemandSettings) -> tuple[list[dict[str, object]], list[TripEvent]]:
    """Generate trip events following the hour-of-day and hotspot pattern."""
    rng = np.random.default_rng(settings.seed)
    drop_probs = np.append(
        np.array([h.weight for h in HOTSPOTS]) / sum(h.weight for h in HOTSPOTS) * 0.7, 0.3
    )
    timed: list[tuple[datetime, dict[str, object]]] = []
    completed: list[TripEvent] = []
    number = 0
    for day in range(settings.days):
        day_factor = float(rng.lognormal(0.0, 0.08))
        burst_spot = int(rng.integers(len(HOTSPOTS)))
        burst_start = int(rng.integers(BURST_FIRST_WINDOW, BURST_LAST_WINDOW + 1))
        has_burst = rng.random() < BURST_PROBABILITY
        for window in range(WINDOWS_PER_DAY):
            start = settings.start_time + timedelta(days=day, seconds=window * WINDOW_SECONDS)
            weekend = start.weekday() >= 5
            profile = WEEKEND_PROFILE if weekend else WEEKDAY_PROFILE
            lam = settings.requests_per_day * day_factor * profile[start.hour] / sum(profile) / 4
            in_burst = has_burst and burst_start <= window < burst_start + BURST_WINDOWS
            if in_burst:
                lam *= BURST_VOLUME_BOOST
            pickup_probs = mixture(start.hour, weekend, burst_spot if in_burst else None)
            for _ in range(int(rng.poisson(lam))):
                number += 1
                requested_at = start + _seconds(rng, 0, WINDOW_SECONDS)
                events, done = _lifecycle(
                    rng, settings, number, requested_at, pickup_probs, drop_probs
                )
                timed.extend(events)
                if done is not None:
                    completed.append(done)
    timed.sort(key=lambda pair: pair[0])
    return [event for _, event in timed], completed


def generate_gps(settings: DemandSettings) -> list[dict[str, object]]:
    """GPS pings from the real GPS simulator, thinned so fewer drivers are online at night."""
    simulator = GPSSimulator(
        seed=settings.seed,
        num_drivers=settings.drivers,
        ping_interval_seconds=WINDOW_SECONDS,
        start_time=settings.start_time,
    )
    pings = simulator.generate_pings(settings.days * WINDOWS_PER_DAY)
    rng = np.random.default_rng(settings.seed + 2)
    return [p.to_dict() for p in pings if rng.random() < ONLINE_SHARE[p.event_ts.hour]]


def generate(settings: DemandSettings) -> DemandData:
    """Generate trips, completed trips (for payments) and GPS pings."""
    trips, completed = generate_trips(settings)
    return DemandData(trips=trips, completed=completed, gps=generate_gps(settings))
