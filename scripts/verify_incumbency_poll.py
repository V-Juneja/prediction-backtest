"""Independent clustered coefficient solve and forecast timing/arithmetic audit."""

import json
import math
from collections import defaultdict

import numpy as np
from scipy.stats import t

from scripts.kalshi_incumbency_poll_model import OUT


def solve(residuals, flags, enabled):
    grouped = defaultdict(list)
    for row in residuals:
        grouped[row["cycle"]].append(row["error"])
    cycles = sorted(grouped)
    x = np.array([[1, flags[c]] for c in cycles], dtype=float)
    y = np.array([np.mean(grouped[c]) for c in cycles])
    if enabled:
        beta = np.linalg.solve(x.T @ x + np.diag([0, 4]), x.T @ y)
        return float(beta[0]), float(beta[1])
    return float(y.mean()), 0.0


def main():
    cal = json.loads((OUT / "calibration.json").read_text())
    flags = {int(k): v for k, v in cal["flags"].items()}
    assert flags == {2000: 0, 2004: -1, 2008: 0, 2012: 1, 2016: 0, 2020: -1}
    assert cal["current_flag"]["value"] == 0
    residuals = cal["residuals"]
    for model, parameters in cal["models"].items():
        enabled = model == "candidate_incumbency_corrected"
        intercept, coefficient = solve(residuals, flags, enabled)
        assert math.isclose(parameters["intercept"], intercept, abs_tol=1e-12)
        assert math.isclose(parameters["coefficient"], coefficient, abs_tol=1e-12)
        for fold in parameters["folds"]:
            train = [r for r in residuals if r["cycle"] != fold["held_cycle"]]
            a, b = solve(train, flags, enabled)
            assert fold["held_cycle"] not in fold["training_cycles"]
            assert max(fold["training_cycles"]) < 2024
            assert math.isclose(fold["intercept"], a, abs_tol=1e-12)
            assert math.isclose(fold["coefficient"], b, abs_tol=1e-12)
            errors = [
                r["error"] - a - b * flags[fold["held_cycle"]]
                for r in residuals
                if r["cycle"] == fold["held_cycle"]
            ]
            assert np.allclose(errors, fold["errors"], atol=1e-12)
        sigma = max(
            3,
            math.sqrt(
                np.mean([f["state_variance"] for f in parameters["folds"]])
                + np.mean([f["mean"] ** 2 for f in parameters["folds"]])
            ),
        )
        assert math.isclose(sigma, parameters["sigma"], abs_tol=1e-12)
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    for row in forecasts:
        assert cal["current_flag"]["available"] <= row["decision"]
        assert all(p["available"] <= row["decision"] for p in row["source_poll_keys"])
        parameters = cal["models"][row["model"]]
        aggregate = row["aggregate"]
        members = aggregate["members"]
        weighted = sum((p["raw_margin"] + p["correction"]) * p["weight"] for p in members) / sum(
            p["weight"] for p in members
        )
        assert math.isclose(weighted, aggregate["margin"], abs_tol=1e-12)
        mean = weighted + parameters["intercept"]
        assert math.isclose(mean, row["mean"], abs_tol=1e-12)
        assert math.isclose(
            row["p_dem"],
            float(t.cdf(mean / parameters["scale"], df=parameters["df"])),
            abs_tol=1e-12,
        )
    result = {
        "status": "passed",
        "prior_election_clusters": len(flags),
        "state_cycle_residuals": len(residuals),
        "forecasts": len(forecasts),
        "scope": "Independent coefficient/forecast arithmetic and timing, not original receipt authentication or future profitability",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
