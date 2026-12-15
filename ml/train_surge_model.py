"""Train a 15-minute demand forecast per zone and derive a surge recommendation.

Reads the local Gold mart written by ml/local_gold.py (SYNTHETIC data) and predicts the
number of ride requests in each zone in the NEXT 15-minute window. A surge band is then
derived from predicted demand against the idle drivers currently in the zone.

The model is compared with three simple baselines on a time-based split (the last days are
the test set). Because the demand pattern was written for this project, the result shows
that the pipeline works, not how accurate it would be on real Pune data.

Run from the repo root:  python -m ml.train_surge_model
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_absolute_error, mean_poisson_deviance, mean_squared_error

FEATURES = [
    "req_lag0",
    "req_lag1",
    "req_lag2",
    "req_lag3",
    "req_roll4",
    "req_same_slot_yesterday",
    "idle_supply",
    "online_drivers",
    "tgt_hour",
    "tgt_slot",
    "tgt_dow",
    "tgt_is_weekend",
    "zone_lat",
    "zone_lng",
]
PEAK_HOURS = (8, 9, 10, 17, 18, 19)
MODERATE_RATIO = 1.0  # illustrative thresholds, not tuned
HIGH_RATIO = 2.0
SURGE_MULTIPLIER = {"none": 1.0, "moderate": 1.25, "high": 1.5}
DEFAULT_GOLD = Path("data") / "local_gold"
DEFAULT_OUT = Path("data") / "ml"
DEFAULT_REPORT = Path("docs") / "evidence" / "ml"


@dataclass(frozen=True)
class TrainSettings:
    """Settings for one training run."""

    seed: int = 42
    test_days: int = 3
    max_iter: int = 300
    learning_rate: float = 0.06
    max_leaf_nodes: int = 31
    min_samples_leaf: int = 40


def make_features(mart: pd.DataFrame) -> pd.DataFrame:
    """Add lag, seasonal and calendar features, and the next-window target."""
    df = mart.sort_values(["zone_id", "window_start"]).reset_index(drop=True)
    by_zone = df.groupby("zone_id", sort=False)["requests"]
    df["req_lag0"] = df["requests"]
    for lag in (1, 2, 3):
        df[f"req_lag{lag}"] = by_zone.shift(lag)
    df["req_roll4"] = df[["req_lag0", "req_lag1", "req_lag2", "req_lag3"]].mean(axis=1)
    df["req_same_slot_yesterday"] = by_zone.shift(95)  # the window being predicted, one day ago
    df["target"] = by_zone.shift(-1)
    df["target_window"] = df["window_start"] + pd.Timedelta(minutes=15)
    df["tgt_hour"] = df["target_window"].dt.hour
    df["tgt_slot"] = df["tgt_hour"] * 4 + df["target_window"].dt.minute // 15
    df["tgt_dow"] = df["target_window"].dt.day_of_week
    df["tgt_is_weekend"] = (df["tgt_dow"] >= 5).astype(int)
    needed = ["req_lag1", "req_lag2", "req_lag3", "req_same_slot_yesterday", "target"]
    return df.dropna(subset=needed).reset_index(drop=True)


def split_by_time(df: pd.DataFrame, test_days: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Train on the early days and test on the last days (no mixing of past and future)."""
    test_start = df["target_window"].max().normalize() - pd.Timedelta(days=test_days - 1)
    train = df[df["target_window"] < test_start]
    test = df[df["target_window"] >= test_start]
    if train.empty or test.empty:
        raise ValueError("not enough days for the requested train and test split")
    return train.copy(), test.copy()


def surge_band(demand: np.ndarray, supply: np.ndarray) -> np.ndarray:
    """Illustrative rule: demand per idle driver decides none, moderate or high surge."""
    ratio = np.asarray(demand, dtype=float) / (np.asarray(supply, dtype=float) + 1.0)
    return np.select([ratio >= HIGH_RATIO, ratio >= MODERATE_RATIO], ["high", "moderate"], "none")


def zone_hour_baseline(train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    """Mean demand for the same zone, hour and weekday type in the training period."""
    keys = ["zone_id", "tgt_hour", "tgt_is_weekend"]
    means = train.groupby(keys)["target"].mean().rename("baseline")
    merged = test[keys].merge(means.reset_index(), on=keys, how="left")
    hour_means = train.groupby("tgt_hour")["target"].mean()
    fallback = test["tgt_hour"].map(hour_means).to_numpy()
    return merged["baseline"].fillna(pd.Series(fallback)).to_numpy()


def score(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    """MAE and RMSE."""
    return {
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
    }


def coverage_at_k(test: pd.DataFrame, predicted: np.ndarray, k: int = 10) -> float:
    """Share of the next window's demand that falls in the k zones a method ranks highest.

    This is the question operations asks: if surge attention goes to k zones, how much of
    the real demand is covered? Averaged over the test windows that have any demand.
    """
    frame = pd.DataFrame(
        {
            "window": test["target_window"].to_numpy(),
            "zone": test["zone_id"].to_numpy(),
            "actual": test["target"].to_numpy(),
            "predicted": predicted,
        }
    )
    actual = frame.pivot(index="window", columns="zone", values="actual").to_numpy()
    scores = frame.pivot(index="window", columns="zone", values="predicted").to_numpy()
    k = min(k, actual.shape[1])
    top = np.argpartition(-scores, k - 1, axis=1)[:, :k]
    captured = np.take_along_axis(actual, top, axis=1).sum(axis=1)
    total = actual.sum(axis=1)
    has_demand = total > 0
    return float((captured[has_demand] / total[has_demand]).mean())


def evaluate(train: pd.DataFrame, test: pd.DataFrame, settings: TrainSettings):
    """Fit the model, run the baselines, and return metrics, predictions and the model."""
    model = HistGradientBoostingRegressor(
        loss="poisson",
        max_iter=settings.max_iter,
        learning_rate=settings.learning_rate,
        max_leaf_nodes=settings.max_leaf_nodes,
        min_samples_leaf=settings.min_samples_leaf,
        random_state=settings.seed,
    )
    model.fit(train[FEATURES], train["target"])

    actual = test["target"].to_numpy()
    predictions = {
        "model": np.clip(model.predict(test[FEATURES]), 0, None),
        "persistence": test["req_lag0"].to_numpy(dtype=float),
        "seasonal_naive": test["req_same_slot_yesterday"].to_numpy(dtype=float),
        "zone_hour_mean": zone_hour_baseline(train, test),
    }
    supply = test["idle_supply"].to_numpy()
    actual_band = surge_band(actual, supply)
    peak = test["tgt_hour"].isin(PEAK_HOURS).to_numpy()

    metrics: dict[str, dict[str, float]] = {}
    for name, predicted in predictions.items():
        row = score(actual, predicted)
        row["peak_mae"] = float(mean_absolute_error(actual[peak], predicted[peak]))
        safe = np.clip(predicted, 1e-3, None)
        row["poisson_deviance"] = float(mean_poisson_deviance(actual, safe))
        row["coverage_at_10"] = coverage_at_k(test, predicted)
        metrics[name] = row
    metrics["oracle"] = {"coverage_at_10": coverage_at_k(test, actual.astype(float))}
    return metrics, predictions, actual_band, model


def importance_table(model, test: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Permutation importance on a sample of the test set."""
    sample = test.sample(n=min(20000, len(test)), random_state=seed)
    result = permutation_importance(
        model,
        sample[FEATURES],
        sample["target"],
        n_repeats=3,
        random_state=seed,
        scoring="neg_mean_absolute_error",
    )
    table = pd.DataFrame({"feature": FEATURES, "importance_mae": result.importances_mean.round(5)})
    return table.sort_values("importance_mae", ascending=False).reset_index(drop=True)


def prediction_table(test, predictions, actual_band) -> pd.DataFrame:
    """One row per zone and window with the actual and predicted demand and surge band."""
    out = test[["zone_id", "zone_lat", "zone_lng", "window_start", "target_window"]].copy()
    out["idle_supply"] = test["idle_supply"].to_numpy()
    out["actual_requests"] = test["target"].to_numpy()
    out["predicted_requests"] = predictions["model"].round(3)
    out["persistence"] = predictions["persistence"]
    out["seasonal_naive"] = predictions["seasonal_naive"]
    out["zone_hour_mean"] = predictions["zone_hour_mean"].round(3)
    out["actual_band"] = actual_band
    out["predicted_band"] = surge_band(predictions["model"], test["idle_supply"].to_numpy())
    out["recommended_multiplier"] = out["predicted_band"].map(SURGE_MULTIPLIER)
    return out


def save_charts(metrics, table: pd.DataFrame, report_dir: Path) -> list[Path]:
    """Two charts: error by method, and actual vs predicted for the busiest zone."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    report_dir.mkdir(parents=True, exist_ok=True)
    paths = []

    names = ["model", "zone_hour_mean", "seasonal_naive", "persistence"]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    colours = ["#1F4E8C", "#9aa5b1", "#9aa5b1", "#9aa5b1"]
    ax.bar(names, [metrics[n]["mae"] for n in names], color=colours)
    ax.set_ylabel("Mean absolute error (requests per zone per 15 min)")
    ax.set_title("Forecast error on the test days (synthetic data)")
    fig.tight_layout()
    paths.append(report_dir / "mae-by-method.png")
    fig.savefig(paths[-1], dpi=130)
    plt.close(fig)

    busiest = table.groupby("zone_id")["actual_requests"].sum().idxmax()
    zone = table[table["zone_id"] == busiest].sort_values("target_window")
    fig, ax = plt.subplots(figsize=(10, 4.5))
    ax.plot(zone["target_window"], zone["actual_requests"], label="actual", color="#333333", lw=1)
    ax.plot(zone["target_window"], zone["predicted_requests"], label="model", color="#1F4E8C")
    ax.plot(
        zone["target_window"],
        zone["seasonal_naive"],
        label="same time yesterday",
        color="#C9A227",
        lw=1,
        alpha=0.8,
    )
    ax.set_ylabel("Requests in the next 15 minutes")
    ax.set_title(f"Busiest zone {busiest}: actual vs predicted (synthetic data)")
    ax.legend()
    fig.autofmt_xdate()
    fig.tight_layout()
    paths.append(report_dir / "busiest-zone-forecast.png")
    fig.savefig(paths[-1], dpi=130)
    plt.close(fig)
    return paths


def log_to_mlflow(settings, metrics, model, files: list[Path]) -> str:
    """Track the run with MLflow if it is installed. Never stops the training."""
    try:
        import mlflow
        import mlflow.sklearn

        mlflow.set_experiment("urbanpulse-surge-demand")
        with mlflow.start_run(run_name="hist-gradient-boosting"):
            mlflow.log_params(
                {
                    "seed": settings.seed,
                    "test_days": settings.test_days,
                    "max_iter": settings.max_iter,
                    "learning_rate": settings.learning_rate,
                    "max_leaf_nodes": settings.max_leaf_nodes,
                    "min_samples_leaf": settings.min_samples_leaf,
                    "data": "synthetic",
                }
            )
            for method, values in metrics.items():
                for key, value in values.items():
                    if not np.isnan(value):
                        mlflow.log_metric(f"{method}_{key}", value)
            for path in files:
                mlflow.log_artifact(str(path))
            trusted = ["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor"]
            try:
                mlflow.sklearn.log_model(model, name="model", skops_trusted_types=trusted)
            except TypeError:  # older MLflow without these options
                mlflow.sklearn.log_model(model, "model")
        return "logged to MLflow (run 'mlflow ui' to browse)"
    except Exception as exc:  # tracking is optional and must not break training
        reason = str(exc).splitlines()[0][:150] if str(exc) else type(exc).__name__
        return f"MLflow tracking skipped: {reason}"


def render_report(settings, rows: dict[str, int], metrics, importance, mlflow_note: str) -> str:
    """Markdown results for the repository."""
    labels = {
        "model": "Gradient boosting model",
        "zone_hour_mean": "Baseline: average for the zone and hour",
        "seasonal_naive": "Baseline: same time yesterday",
        "persistence": "Baseline: same as the last window",
    }
    lines = [
        "# Surge demand model results",
        "",
        "**Synthetic data, local run.** The demand pattern was written for this project, so "
        "these results show that the pipeline works, not how accurate a model would be on real "
        "Pune data.",
        "",
        f"- Seed {settings.seed}; test set = the last {settings.test_days} days (time-based split)",
        f"- Rows: {rows['train']} train, {rows['test']} test, {rows['zones']} zones",
        "- Target: requests in the next 15 minutes in the same zone",
        "- Surge recommendation rule (illustrative, not tuned, not scored as a classifier): demand "
        "per idle driver below 1.0 is none, below 2.0 is moderate (1.25x), 2.0 or more is high "
        "(1.5x). A forecast of the expected count cannot catch random single-window spikes.",
        f"- Experiment tracking: {mlflow_note}",
        "",
        "## Test results",
        "",
        "| Method | MAE | RMSE | Peak-hours MAE | Poisson deviance | Top-10 zone coverage |",
        "|---|---|---|---|---|---|",
    ]
    for name, label in labels.items():
        m = metrics[name]
        lines.append(
            f"| {label} | {m['mae']:.4f} | {m['rmse']:.4f} | {m['peak_mae']:.4f} | "
            f"{m['poisson_deviance']:.4f} | {m['coverage_at_10']:.3f} |"
        )
    oracle = metrics["oracle"]["coverage_at_10"]
    lines.append(f"| Perfect ranking (reference) | | | | | {oracle:.3f} |")
    best = min(("persistence", "seasonal_naive", "zone_hour_mean"), key=lambda n: metrics[n]["mae"])
    gain = 1 - metrics["model"]["mae"] / metrics[best]["mae"]
    lines += [
        "",
        f"Best baseline by MAE: {labels[best].replace('Baseline: ', '')}. "
        f"The model's MAE is {gain:+.1%} compared with that baseline (negative means the model is "
        "worse by this measure).",
        "",
        "Top-10 zone coverage is the share of the next window's real demand that falls in the 10 "
        "zones a method ranks highest, averaged over the test windows. MAE alone hides this, "
        "because most zone-windows have zero requests.",
        "",
        "## Most important features",
        "",
        "| Feature | Importance (increase in MAE when shuffled) |",
        "|---|---|",
    ]
    for _, row in importance.head(8).iterrows():
        lines.append(f"| {row['feature']} | {row['importance_mae']:.5f} |")
    lines += [
        "",
        "![MAE by method](mae-by-method.png)",
        "",
        "![Busiest zone](busiest-zone-forecast.png)",
        "",
    ]
    return "\n".join(lines)


def train(
    gold_dir: Path,
    out_dir: Path,
    report_dir: Path,
    settings: TrainSettings | None = None,
    use_mlflow: bool = True,
) -> dict:
    """Run the whole training job and write predictions, metrics and a report."""
    settings = settings or TrainSettings()
    mart = pd.read_csv(gold_dir / "mart_zone_demand_15min.csv", parse_dates=["window_start"])
    data = make_features(mart)
    train_df, test_df = split_by_time(data, settings.test_days)
    metrics, predictions, actual_band, model = evaluate(train_df, test_df, settings)
    importance = importance_table(model, test_df, settings.seed)
    table = prediction_table(test_df, predictions, actual_band)

    out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_dir / "predictions.csv", index=False, lineterminator="\n")
    importance.to_csv(out_dir / "feature_importance.csv", index=False, lineterminator="\n")
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    charts = save_charts(metrics, table, report_dir)

    note = "not used (--no-mlflow)"
    if use_mlflow:
        files = [out_dir / "metrics.json", out_dir / "feature_importance.csv", *charts]
        note = log_to_mlflow(settings, metrics, model, files)
    rows = {"train": len(train_df), "test": len(test_df), "zones": int(data["zone_id"].nunique())}
    report = render_report(settings, rows, metrics, importance, note)
    (report_dir / "model-results.md").write_text(report, encoding="utf-8", newline="\n")
    return {"metrics": metrics, "rows": rows, "mlflow": note}


def main(argv: list[str] | None = None) -> int:
    """Command line entry point."""
    parser = argparse.ArgumentParser(description="Train the surge demand model (synthetic data)")
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--test-days", type=int, default=3)
    parser.add_argument("--no-mlflow", action="store_true")
    args = parser.parse_args(argv)

    settings = TrainSettings(seed=args.seed, test_days=args.test_days)
    result = train(args.gold, args.out, args.report, settings, use_mlflow=not args.no_mlflow)
    for name, values in result["metrics"].items():
        if "mae" in values:  # the "oracle" entry only holds a coverage value
            print(f"{name:16s} MAE {values['mae']:.4f}  RMSE {values['rmse']:.4f}")
    print(f"Rows: {result['rows']}")
    print(f"MLflow: {result['mlflow']}")
    print(f"Report: {args.report / 'model-results.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
