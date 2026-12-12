"""Frozen retail prequential forecasts, with train-only scaling and calibration."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge

from scripts.collect_retail_releases import OUT
from scripts.extract_cpi_vintages import shift
from scripts.extract_retail_features import FEATURES

SPEC = Path("experiments/specs/retail_nowcast_v1.json")
MODELS = ("card_auto_fuel_ridge", "retail_ar_control", "last_print_control")


def forecast(current, rows, model):
    if model not in MODELS:
        raise ValueError("Unknown retail model")
    training = sorted(
        [
            r
            for r in rows
            if shift(current["target"], -84) <= r["target"] < current["target"]
            and r["available"] < current["decision"]
        ],
        key=lambda r: r["target"],
    )[-60:]
    if len(training) < 30:
        return None
    if model == "last_print_control":
        mean = current["features"][0]
    else:
        n = 8 if model == "card_auto_fuel_ridge" else 3
        x = np.array([r["features"][:n] for r in training], dtype=float)
        center, scale = x.mean(axis=0), x.std(axis=0)
        scale[scale == 0] = 1
        fit = Ridge(alpha=10).fit((x - center) / scale, np.array([r["headline"] for r in training]))
        mean = float(fit.predict((np.array(current["features"][:n])[None, :] - center) / scale)[0])
    return {
        **current,
        "model": model,
        "raw_mean": mean,
        "training_targets": [r["target"] for r in training],
    }


def calibrate(current, records):
    older = sorted(
        [
            r
            for r in records
            if r["model"] == current["model"]
            and r["target"] < current["target"]
            and r["available"] < current["decision"]
        ],
        key=lambda r: r["target"],
    )[-24:]
    if len(older) < 12:
        return None
    errors = np.array([r["headline"] - r["raw_mean"] for r in older])
    sigma = max(0.2, float(errors.std(ddof=1)))
    return {
        **current,
        "mean": current["raw_mean"] + float(errors.mean()),
        "sigma": sigma,
        "scale": sigma * math.sqrt(1 + 1 / len(older)),
        "df": len(older) - 1,
        "calibration_targets": [r["target"] for r in older],
    }


def main():
    data = json.loads(FEATURES.read_text())
    rows = sorted(data["rows"], key=lambda r: r["target"])
    raw, calibrated = [], []
    for row in rows:
        for model in MODELS:
            result = forecast(row, rows, model)
            if result is None:
                continue
            ready = calibrate(result, raw)
            raw.append(result)
            if ready:
                calibrated.append(ready)
    result = {
        "raw_forecasts": raw,
        "forecasts": calibrated,
        "feature_sha256": hashlib.sha256(FEATURES.read_bytes()).hexdigest(),
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "scope": "Prequential own-cutoff public vintage forecasts; price replay not included",
    }
    (OUT / "forecasts.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "vectors": len(rows),
                "raw_forecasts": len(raw),
                "calibrated_forecasts": len(calibrated),
            }
        )
    )


if __name__ == "__main__":
    main()
