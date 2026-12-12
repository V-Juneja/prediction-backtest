"""Frozen past-season weather logistic model and matched weather-free control."""

import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression

from scripts.extract_mlb_weather_inputs import OUT, utc

SPEC = Path("experiments/specs/mlb_weather_v1.json")


def elo_features(labels, decisions, config):
    events = []
    for year in range(2022, 2027):
        events.append((datetime(year, 1, 1, tzinfo=timezone.utc), 0, year, None))
    for row in labels:
        events.append((utc(row["label_available"]), 1, row["game_pk"], row))
    for row in decisions:
        events.append((utc(row["decision"]), 2, row["game_pk"], row))
    ratings = defaultdict(lambda: float(config["initial"]))
    result, known, last = {}, 0, None
    for time, kind, key, row in sorted(events, key=lambda x: x[:3]):
        if kind == 0:
            for team in list(ratings):
                ratings[team] = config["initial"] + config["offseason_carry"] * (ratings[team] - config["initial"])
            continue
        home, away = row["home_team"], row["away_team"]
        log_odds = math.log(10) * (ratings[home] + config["home_advantage_points"] - ratings[away]) / 400
        if kind == 1:
            p = 1 / (1 + math.exp(-log_odds))
            change = config["k"] * (row["home_win"] - p)
            ratings[home] += change
            ratings[away] -= change
            known += 1
            last = time.isoformat()
        else:
            result[key] = {"elo_log_odds": log_odds, "known_results": known, "last_known_label_available": last}
    return result


def vector(row, elo, with_weather):
    park = int(row["venue"] == 17)
    x = [elo["elo_log_odds"], park]
    return x + row["weather"] + [park * v for v in row["weather"]] if with_weather else x


def main():
    spec = json.loads(SPEC.read_text())
    inputs = json.loads((OUT / "source_inputs.json").read_text())
    rows = inputs["weather_rows"]
    elo = elo_features(inputs["elo_label_candidates"], rows, spec["elo"])
    training = sorted((r for r in rows if r["season"] in spec["training_seasons"]), key=lambda r: (r["start"], r["game_pk"]))
    evaluation = sorted((r for r in rows if r["season"] == spec["evaluation_season"]), key=lambda r: (r["start"], r["game_pk"]))
    if len(training) < spec["minimum_training_games"]:
        raise ValueError("Insufficient fixed past-season training")
    if max(utc(r["label_available"]) for r in training) >= min(utc(r["decision"]) for r in evaluation):
        raise ValueError("Training label not known before evaluation")
    models, forecasts = [], []
    for name, with_weather in (("park_weather_logistic", True), ("elo_park_control", False)):
        x = np.array([vector(r, elo[r["game_pk"]], with_weather) for r in training])
        y = np.array([r["home_win"] for r in training])
        model = LogisticRegression(C=1, solver="lbfgs", max_iter=2000, tol=1e-10).fit(x, y)
        if max(model.n_iter_) >= 2000:
            raise ValueError("Model failed convergence gate")
        models.append({"model": name, "coef": model.coef_[0].tolist(), "intercept": float(model.intercept_[0]), "training_games": len(training), "training_game_ids": [r["game_pk"] for r in training], "latest_training_label_available": max(r["label_available"] for r in training)})
        for row in evaluation:
            e = elo[row["game_pk"]]
            features = vector(row, e, with_weather)
            probability = float(model.predict_proba([features])[0, 1])
            forecasts.append(dict(row, model=name, home_probability=probability, model_features=features, **e))
    output = {"models": models, "forecasts": forecasts, "source_inputs_sha256": hashlib.sha256((OUT / "source_inputs.json").read_bytes()).hexdigest(), "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(), "scope": "Forecast candidates only; contract original starts and payoff definitions remain to qualify"}
    (OUT / "forecasts.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"training_games": len(training), "evaluation_games": len(evaluation), "forecasts": len(forecasts)}))


if __name__ == "__main__":
    main()
