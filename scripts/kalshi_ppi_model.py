"""Pre-release PPI forecasts with each training vector frozen at its own cutoff."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from pandas.tseries.holiday import USFederalHolidayCalendar
from sklearn.linear_model import Ridge

from scripts.collect_ppi_vintages import SERIES
from scripts.extract_cpi_vintages import shift
from scripts.extract_ppi_headlines import DATA

SPEC = Path("experiments/specs/ppi_model_v2.json")
OUT = Path("reports/kalshi/ppi_model_v2")


def holidays():
    return {
        d.date().isoformat()
        for d in USFederalHolidayCalendar().holidays(start="2010-01-01", end="2027-12-31")
    }


def decision(release_date, holiday_dates):
    day = datetime.fromisoformat(release_date) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    if day.date().isoformat() in holiday_dates:
        return None
    return int(day.replace(hour=12, tzinfo=UTC).timestamp())


def vector(target, cutoff, snapshots):
    chosen = {}
    for series in SERIES:
        eligible = [s for s in snapshots[series] if s["available"] <= cutoff]
        if not eligible:
            return None
        chosen[series] = max(eligible, key=lambda s: s["available"])
        if chosen[series]["observations"].get(target) is not None:
            return None
    features = []
    for series, lag in [("PPIFIS", 1), ("PPIFIS", 2), ("PPIFIS", 3), ("PPIDES", 1), ("WPSID61", 1)]:
        obs = chosen[series]["observations"]
        a, b = obs.get(shift(target, -lag)), obs.get(shift(target, -lag - 1))
        if a is None or b is None:
            return None
        a, b = float(a), float(b)
        if not np.isfinite(a) or not np.isfinite(b) or a <= 0 or b <= 0:
            raise ValueError("Positive finite index required")
        features.append(100 * (a / b - 1))
    return {
        "features": features,
        "source_vintages": {s: chosen[s]["vintage"] for s in SERIES},
        "source_available": {s: chosen[s]["available"] for s in SERIES},
    }


def forecast(current, history, model, spec):
    training = sorted(
        (
            r
            for r in history
            if shift(current["target"], -spec["training_window_months"])
            <= r["target"]
            < current["target"]
            and r["label_available"] < current["decision"]
            and r["label"] is not None
        ),
        key=lambda r: r["target"],
    )[-spec["minimum_training_rows"] :]
    if len(training) < spec["minimum_training_rows"]:
        return None
    if model == "last_change_control":
        mean = current["features"][0]
    elif model in ("energy_intermediate_ridge", "headline_ar_control"):
        n = 5 if model == "energy_intermediate_ridge" else 3
        fit = Ridge(alpha=spec["ridge_alpha"]).fit(
            np.array([r["features"][:n] for r in training]),
            np.array([r["label"] for r in training]),
        )
        mean = float(fit.predict(np.array([current["features"][:n]]))[0])
    else:
        raise ValueError("Unknown PPI model")
    return dict(
        current, model=model, raw_mean=mean, training_targets=[r["target"] for r in training]
    )


def calibrate(current, records, spec):
    history = sorted(
        (
            r
            for r in records
            if r["model"] == current["model"]
            and r["target"] < current["target"]
            and r["label_available"] < current["decision"]
            and r["label"] is not None
        ),
        key=lambda r: r["target"],
    )[-spec["calibration_lookback"] :]
    if len(history) < spec["minimum_calibration_errors"]:
        return None
    errors = np.array([r["label"] - r["raw_mean"] for r in history])
    return {
        "mean": current["raw_mean"] + float(errors.mean()),
        "sigma": max(spec["minimum_sigma"], float(errors.std(ddof=1))),
        "calibration_targets": [r["target"] for r in history],
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    spec = json.loads(SPEC.read_text())
    data = json.loads(DATA.read_text())
    calendar = holidays()
    vectors, diagnostics = [], {"holiday_decision": 0, "missing_asof_vector": 0}
    for release in data["first_releases"]["PPIFIS"]:
        cutoff = decision(release["vintage"], calendar)
        if cutoff is None:
            diagnostics["holiday_decision"] += 1
            continue
        x = vector(release["target"], cutoff, data["snapshots"])
        if x is None:
            diagnostics["missing_asof_vector"] += 1
            continue
        label = release["change"]["headline"] if release["change"] else None
        vectors.append(
            dict(
                x,
                target=release["target"],
                decision=cutoff,
                release_date=release["vintage"],
                label_available=release["available"],
                label=float(label) if label is not None else None,
            )
        )
    records = []
    for current in vectors:
        for model in spec["models"]:
            row = forecast(current, vectors, model, spec)
            if row is not None:
                records.append(row)
    for row in records:
        row["calibrated"] = calibrate(row, records, spec)
    (OUT / "asof_vectors.json").write_text(json.dumps(vectors, indent=2) + "\n")
    (OUT / "forecast_parameters.json").write_text(json.dumps(records, indent=2) + "\n")
    (OUT / "forecast_diagnostics.json").write_text(json.dumps(diagnostics, indent=2) + "\n")
    print(
        json.dumps(
            dict(
                diagnostics,
                vectors=len(vectors),
                raw_forecasts=len(records),
                calibrated_forecasts=sum(r["calibrated"] is not None for r in records),
            )
        )
    )


if __name__ == "__main__":
    main()
