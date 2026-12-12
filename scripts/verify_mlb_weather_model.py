"""Independent delayed-rating recursion, logistic score equations and forecasts."""

import json
import math
from collections import defaultdict

import numpy as np
from scipy.special import expit

from scripts.extract_mlb_weather_inputs import OUT, utc


def main():
    inputs = json.loads((OUT / "source_inputs.json").read_text())
    fitted = json.loads((OUT / "forecasts.json").read_text())
    rows = sorted(inputs["weather_rows"], key=lambda r: (r["decision"], r["game_pk"]))
    releases = sorted(inputs["elo_label_candidates"], key=lambda r: (r["label_available"], r["game_pk"]))
    rating, independent = defaultdict(lambda: 1500.0), {}
    cursor, year = 0, 2022

    def carry(target):
        nonlocal year
        while year < target:
            for team in list(rating):
                rating[team] = 1500 + 0.75 * (rating[team] - 1500)
            year += 1

    for row in rows:
        decision = utc(row["decision"])
        while cursor < len(releases) and utc(releases[cursor]["label_available"]) <= decision:
            known = releases[cursor]
            carry(utc(known["label_available"]).year)
            h, a = known["home_team"], known["away_team"]
            probability = 1 / (1 + 10 ** ((rating[a] - rating[h] - 35) / 400))
            movement = 20 * (known["home_win"] - probability)
            rating[h] += movement
            rating[a] -= movement
            cursor += 1
        carry(decision.year)
        x = math.log(10) * (rating[row["home_team"]] + 35 - rating[row["away_team"]]) / 400
        independent[row["game_pk"]] = x, cursor
        runtime = utc(row["runtime"])
        expected_epoch = ((int(decision.timestamp()) - 21600) // 43200) * 43200
        assert runtime.timestamp() == expected_epoch
        assert utc(row["assumed_forecast_available"]) <= decision
        assert 0 <= (utc(row["forecast_valid"]) - utc(row["start"])).total_seconds() <= 10800

    def features(row, name):
        park = int(row["venue"] == 17)
        base = [independent[row["game_pk"]][0], park]
        return base if name == "elo_park_control" else base + row["weather"] + [park * v for v in row["weather"]]

    training = sorted((r for r in rows if r["season"] < 2026), key=lambda r: (r["start"], r["game_pk"]))
    lookup = {r["game_pk"]: r for r in rows}
    for model in fitted["models"]:
        assert model["training_game_ids"] == [r["game_pk"] for r in training]
        assert all(utc(r["label_available"]) < utc("2026-01-01T00:00:00Z") for r in training)
        x = np.array([features(r, model["model"]) for r in training])
        y = np.array([r["home_win"] for r in training])
        coef = np.array(model["coef"])
        residual = expit(x @ coef + model["intercept"]) - y
        gradient = np.r_[x.T @ residual + coef, residual.sum()]
        assert abs(gradient).max() < 0.0001, (model["model"], gradient.tolist())
    coefficients = {r["model"]: r for r in fitted["models"]}
    for forecast in fitted["forecasts"]:
        row = lookup[forecast["game_pk"]]
        x = features(row, forecast["model"])
        assert np.allclose(x, forecast["model_features"], atol=1e-11, rtol=0)
        assert forecast["known_results"] == independent[row["game_pk"]][1]
        model = coefficients[forecast["model"]]
        expected = float(expit(np.dot(x, model["coef"]) + model["intercept"]))
        assert abs(expected - forecast["home_probability"]) < 1e-12
    result = {"status": "passed", "weather_candidates": len(rows), "training_games": len(training), "forecasts": len(fitted["forecasts"]), "checks": ["independent delayed Elo recursion", "past-season training identity", "L2 logistic first-order optimality", "forecast probability arithmetic", "issued-runtime delay and target-time bounds"], "limitations": "Extracted-source membership and raw quote audits remain separate; no original receipt timestamps are certified."}
    (OUT / "model_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
