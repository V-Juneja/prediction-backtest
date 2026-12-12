"""Past-quarter GDP uncertainty fitted with and without forecaster dispersion."""

import hashlib
import json
import math

import numpy as np
from scipy.optimize import nnls

from scripts.extract_spf_dispersion import OUT, ROOT, SPEC


def forecast(current, rows, model):
    if model not in ("spf_dispersion_variance", "spf_mean_only_control"):
        raise ValueError("Unknown SPF uncertainty model")
    training = sorted(
        [
            r
            for r in rows
            if r["target"] < current["target"] and r["release_available"] < current["decision"]
        ],
        key=lambda r: r["target"],
    )[-40:]
    if len(training) < 30:
        return None
    if current["survey_available"] > current["decision"]:
        raise ValueError("Future survey used")
    errors = np.array([r["actual"] - r["mean"] for r in training])
    bias = float(errors.mean())
    if model == "spf_dispersion_variance":
        x = np.array([[1, r["iqr"] ** 2] for r in training])
        parameters, _ = nnls(x, (errors - bias) ** 2)
        variance = float(parameters[0] + parameters[1] * current["iqr"] ** 2)
    else:
        parameters = np.array([float(errors.var(ddof=1)), 0])
        variance = float(parameters[0])
    sigma = max(0.5, math.sqrt(variance))
    return {
        **current,
        "model": model,
        "forecast_mean": current["mean"] + bias,
        "bias": bias,
        "sigma": sigma,
        "scale": sigma * math.sqrt(1 + 1 / len(training)),
        "df": len(training) - 3,
        "variance_intercept": float(parameters[0]),
        "dispersion_beta": float(parameters[1]),
        "training_targets": [r["target"] for r in training],
    }


def main():
    path = ROOT / "inputs.json"
    rows = json.loads(path.read_text())["rows"]
    models = json.loads(SPEC.read_text())["models"]
    forecasts = [
        f
        for current in rows
        for model in models
        if (f := forecast(current, rows, model)) is not None
    ]
    result = {
        "forecasts": forecasts,
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
    }
    (OUT / "forecasts.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps({"forecasts": len(forecasts), "targets": len({r["target"] for r in forecasts})})
    )


if __name__ == "__main__":
    main()
