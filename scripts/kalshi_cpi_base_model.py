"""As-of NSA monthly nowcasts, exact annual bases and prequential errors."""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge

from scripts.collect_cpi_vintages import OUT
from scripts.extract_cpi_vintages import DATA, shift

SPEC = Path("experiments/specs/cpi_base_effects_v1.json")


def decision(target):
    return int(
        datetime.strptime(shift(target, 1), "%Y-%m").replace(hour=12, tzinfo=UTC).timestamp()
    )


def bridge(previous, year_ago, monthly_log_percent):
    if previous <= 0 or year_ago <= 0:
        raise ValueError("Positive base indices required")
    return 100 * (previous / year_ago * math.exp(monthly_log_percent / 100) - 1)


def raw_forecast(target, snapshots, model, spec):
    cutoff = decision(target)
    eligible = [s for s in snapshots if s["available"] <= cutoff]
    if not eligible:
        return None
    vintage = max(eligible, key=lambda s: s["available"])
    obs = vintage["observations"]
    if obs.get(target) is not None:
        return None

    def index(month):
        value = obs.get(month)
        return float(value) if value is not None else None

    previous, year_ago, four_prior, thirteen_prior = [
        index(shift(target, k)) for k in (-1, -12, -4, -13)
    ]
    if any(v is None for v in (previous, year_ago, four_prior, thirteen_prior)):
        return None

    def features(month):
        a, b = index(shift(month, -1)), index(shift(month, -4))
        if a is None or b is None:
            return None
        return [float(int(month[-2:]) == i) for i in range(1, 13)] + [100 * math.log(a / b) / 3]

    training = []
    for month in sorted(obs):
        if not shift(target, -spec["training_window_months"]) <= month < target:
            continue
        current, prior, x = index(month), index(shift(month, -1)), features(month)
        if current is not None and prior is not None and x is not None:
            training.append((month, x, 100 * math.log(current / prior)))
    training = training[-spec["minimum_training_rows"] :]
    if len(training) < spec["minimum_training_rows"]:
        return None
    same_month = [r[2] for r in training if r[0][-2:] == target[-2:]]
    if len(same_month) < 3:
        return None
    monthly = None
    if model == "seasonal_momentum_index_bridge":
        fit = Ridge(alpha=1).fit(
            np.array([r[1] for r in training]), np.array([r[2] for r in training])
        )
        monthly = float(fit.predict(np.array([features(target)]))[0])
        mean = bridge(previous, year_ago, monthly)
    elif model == "seasonal_index_bridge_control":
        monthly = float(np.mean(same_month))
        mean = bridge(previous, year_ago, monthly)
    elif model == "last_yoy_index_control":
        mean = 100 * (previous / thirteen_prior - 1)
    else:
        raise ValueError("Unknown base-effects model")
    return {
        "target": target,
        "decision": cutoff,
        "model": model,
        "raw_yoy_mean": mean,
        "monthly_log_nowcast": monthly,
        "previous_index": previous,
        "year_ago_index": year_ago,
        "snapshot_vintage": vintage["vintage"],
        "snapshot_available": vintage["available"],
        "training_targets": [r[0] for r in training],
    }


def calibrate(current, records, spec):
    history = sorted(
        (
            r
            for r in records
            if r["model"] == current["model"]
            and r["target"] < current["target"]
            and r.get("label_available") is not None
            and r["label_available"] < current["decision"]
            and r.get("realized_yoy") is not None
        ),
        key=lambda r: r["target"],
    )[-spec["calibration_lookback"] :]
    if len(history) < spec["minimum_calibration_errors"]:
        return None
    errors = np.array([r["realized_yoy"] - r["raw_yoy_mean"] for r in history])
    return {
        "mean": current["raw_yoy_mean"] + float(errors.mean()),
        "sigma": max(spec["minimum_annual_sigma"], float(errors.std(ddof=1))),
        "calibration_targets": [r["target"] for r in history],
    }


def main():
    spec = json.loads(SPEC.read_text())
    data = json.loads(DATA.read_text())
    releases = {r["target"]: r for r in data["first_releases"]}
    target = min(releases)
    records = []
    while target <= max(releases):
        for model in spec["models"]:
            row = raw_forecast(target, data["snapshots"], model, spec)
            if row is None:
                continue
            release = releases.get(target)
            row["label_available"] = release["available"] if release else None
            row["realized_yoy"] = (
                float(release["yoy"]["unrounded_yoy"]) if release and release["yoy"] else None
            )
            records.append(row)
        target = shift(target, 1)
    for row in records:
        row["calibrated"] = calibrate(row, records, spec)
    (OUT / "forecast_parameters.json").write_text(json.dumps(records, indent=2) + "\n")
    print(
        json.dumps(
            {
                "raw_forecasts": len(records),
                "calibrated_forecasts": sum(r["calibrated"] is not None for r in records),
            }
        )
    )


if __name__ == "__main__":
    main()
