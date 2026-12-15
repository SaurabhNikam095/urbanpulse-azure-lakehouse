"""Tests for the local Gold build and the surge demand model (synthetic data)."""

import pytest

np = pytest.importorskip("numpy")
pd = pytest.importorskip("pandas")
pytest.importorskip("sklearn")
pytest.importorskip("matplotlib")

from ml.local_gold import GoldSettings, build  # noqa: E402
from ml.synthetic_demand import DemandSettings  # noqa: E402
from ml.train_surge_model import (  # noqa: E402
    TrainSettings,
    coverage_at_k,
    main,
    make_features,
    split_by_time,
    surge_band,
    train,
)

SMALL = GoldSettings(
    demand=DemandSettings(seed=7, days=5, requests_per_day=1500, drivers=60),
    min_zone_requests=20,
)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("gold")
    tables, _ = build(SMALL, out)
    return out, tables


def test_all_tables_are_written_without_any_pii(built):
    out, tables = built
    for name in tables:
        assert (out / f"{name}.csv").exists()
        columns = " ".join(tables[name].columns).lower()
        assert "phone" not in columns
        assert "email" not in columns


def test_zone_ids_follow_the_dbt_rule_and_trip_ids_are_unique(built):
    _, tables = built
    zones = tables["dim_zone"]
    assert zones["zone_id"].str.startswith("Z_").all()
    assert tables["fact_trips"]["trip_id"].is_unique
    assert set(tables["mart_zone_demand_15min"]["zone_id"]) <= set(zones["zone_id"])


def test_only_a_few_payments_point_to_trips_missing_from_the_trips_table(built):
    # A trip whose 'requested' event was stored as late (or quarantined) is left out of
    # fact_trips, but its payment still arrives. That is expected and should stay small.
    _, tables = built
    known = tables["fact_payments"]["trip_id"].isin(tables["fact_trips"]["trip_id"])
    assert (~known).mean() < 0.08


def test_zone_demand_mart_matches_the_trips_table(built):
    _, tables = built
    mart = tables["mart_zone_demand_15min"]
    trips = tables["fact_trips"]
    windows = set(mart["window_start"])
    zones = set(mart["zone_id"])
    in_grid = trips[
        trips["pickup_zone_id"].isin(zones) & trips["requested_at"].dt.floor("15min").isin(windows)
    ]
    assert int(mart["requests"].sum()) == len(in_grid)


def test_evening_peak_is_busier_than_the_night(built):
    _, tables = built
    trips = tables["fact_trips"]
    weekday = trips[trips["requested_at"].dt.day_of_week < 5]
    hours = weekday["requested_at"].dt.hour
    assert (hours.isin([17, 18, 19])).sum() > 3 * (hours.isin([2, 3, 4])).sum()


def test_demand_is_concentrated_in_hotspots(built):
    _, tables = built
    per_zone = tables["fact_trips"]["pickup_zone_id"].value_counts()
    top_tenth = per_zone.head(max(1, len(per_zone) // 10)).sum()
    assert top_tenth / per_zone.sum() > 0.3


def test_same_settings_give_the_same_tables(tmp_path, built):
    _, tables = built
    again, _ = build(SMALL, tmp_path)
    assert again["fact_trips"].equals(tables["fact_trips"])


def test_features_look_only_at_the_past():
    windows = pd.date_range("2026-11-02", periods=300, freq="15min")
    mart = pd.DataFrame(
        {
            "zone_id": "Z_1",
            "window_start": windows,
            "requests": np.arange(300),
            "idle_supply": 0,
            "online_drivers": 0,
            "zone_lat": 18.5,
            "zone_lng": 73.8,
        }
    )
    features = make_features(mart)
    row = features.iloc[0]
    index = int(row["req_lag0"])
    assert row["req_lag1"] == index - 1
    assert row["target"] == index + 1
    assert row["req_same_slot_yesterday"] == index + 1 - 96


def test_the_time_split_never_mixes_past_and_future():
    windows = pd.date_range("2026-11-02", periods=96 * 6, freq="15min")
    mart = pd.DataFrame(
        {
            "zone_id": "Z_1",
            "window_start": windows,
            "requests": 1,
            "idle_supply": 0,
            "online_drivers": 0,
            "zone_lat": 18.5,
            "zone_lng": 73.8,
        }
    )
    train_df, test_df = split_by_time(make_features(mart), test_days=2)
    assert train_df["target_window"].max() < test_df["target_window"].min()


def test_surge_band_rule():
    bands = surge_band(np.array([0, 1.5, 3, 3]), np.array([0, 0, 0, 5]))
    assert list(bands) == ["none", "moderate", "high", "none"]


def test_coverage_is_one_for_a_perfect_ranking_and_lower_for_a_reversed_one():
    windows = pd.date_range("2026-11-02", periods=4, freq="15min")
    rows = [(w, z, float(z)) for w in windows for z in range(1, 6)]
    frame = pd.DataFrame(rows, columns=["target_window", "zone_id", "target"])
    perfect = coverage_at_k(frame, frame["target"].to_numpy(), k=2)
    reversed_ = coverage_at_k(frame, -frame["target"].to_numpy(), k=2)
    assert perfect == pytest.approx(9 / 15)  # zones 5 and 4 hold 9 of the 15 requests
    assert reversed_ == pytest.approx(3 / 15)  # zones 1 and 2 hold 3 of the 15 requests


def test_training_writes_results_and_beats_the_lag_baselines(built, tmp_path):
    gold, _ = built
    result = train(
        gold, tmp_path / "ml", tmp_path / "report", TrainSettings(test_days=1), use_mlflow=False
    )
    metrics = result["metrics"]
    for name in ("model", "persistence", "seasonal_naive", "zone_hour_mean"):
        assert np.isfinite(metrics[name]["mae"])
    assert metrics["model"]["rmse"] < metrics["persistence"]["rmse"]
    assert metrics["model"]["rmse"] < metrics["seasonal_naive"]["rmse"]
    predictions = pd.read_csv(tmp_path / "ml" / "predictions.csv")
    assert (predictions["predicted_requests"] >= 0).all()
    assert set(predictions["predicted_band"]) <= {"none", "moderate", "high"}
    assert (tmp_path / "report" / "model-results.md").exists()
    assert (tmp_path / "report" / "mae-by-method.png").exists()


def test_the_command_line_entry_point_runs_and_prints_results(built, tmp_path, capsys):
    gold, _ = built
    code = main(
        [
            "--gold",
            str(gold),
            "--out",
            str(tmp_path / "ml"),
            "--report",
            str(tmp_path / "report"),
            "--test-days",
            "1",
            "--no-mlflow",
        ]
    )
    assert code == 0
    assert "persistence" in capsys.readouterr().out
