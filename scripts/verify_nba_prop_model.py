"""Independent role caps, prior-rate arithmetic and special-function probabilities."""

import json
import math

import pandas as pd
from scipy.special import betainc, gammainc

from scripts.kalshi_nba_prop_model import OUT, point_boxes
from scripts.verify_nba_injury_model import projected


def capped(roles):
    active = {p: r["playing_probability"] * r["mean_minutes_when_played"] for p, r in roles.items() if r["playing_probability"] > 0 and r["mean_minutes_when_played"] > 0}
    result, remaining = {}, 240.0
    while active:
        multiplier = remaining / sum(active.values())
        hits = [p for p, w in active.items() if multiplier * w > 48 * roles[p]["playing_probability"] + 1e-10]
        if not hits:
            result.update({p: multiplier * w for p, w in active.items()})
            break
        for player in hits:
            result[player] = 48 * roles[player]["playing_probability"]
            remaining -= result[player]
            del active[player]
    assert abs(sum(result.values()) - 240) < 1e-7
    return result


def main():
    frame, _ = point_boxes()
    fitted = json.loads((OUT / "forecasts.json").read_text())["forecasts"]
    reports = {r["report_time"]: r for r in json.loads(open("reports/kalshi/nba_injury_v1/report_inputs.json").read())["reports"]}
    calibration = json.loads(open("reports/kalshi/nba_injury_v1/calibration_inputs.json").read())
    probabilities = {k: v["beta11_mean"] for k, v in calibration["probabilities"].items()}
    roles_cache = {}
    for forecast in fitted:
        decision = pd.Timestamp(forecast["decision"])
        assert decision == pd.Timestamp(forecast["start"]) - pd.Timedelta(hours=1)
        assert pd.Timestamp(forecast["assumed_report_available"]) <= decision
        assert pd.Timestamp(calibration["cutoff"]) <= decision
        key = forecast["game_id"], forecast["report_time"]
        if key not in roles_cache:
            _, roles = projected(frame, forecast, decision, [reports[forecast["report_time"]]], 0, probabilities, {"intercept": 0, "coef": {}})
            roles_cache[key] = roles, {club: capped(players) for club, players in roles.items()}
        roles, allocation = roles_cache[key]
        player, club = forecast["player_id"], forecast["club"]
        role = roles[club][player]
        assert role["source_game_ids"] == forecast["role"]["source_game_ids"]
        assert forecast["game_id"] not in role["source_game_ids"]
        assert abs(role["playing_probability"] - forecast["playing_probability"]) < 1e-12
        minutes = allocation[club].get(player, 0) / role["playing_probability"]
        assert abs(minutes - forecast["conditional_minutes"]) < 1e-8
        history = frame[(frame.athlete_id == player) & (frame.start + pd.Timedelta(hours=48) < decision) & (frame.start >= decision - pd.Timedelta(days=365)) & frame.points.notna() & (frame.minutes > 0)].sort_values(["start", "game_id"]).tail(30)
        assert list(history.game_id) == [r["game_id"] for r in forecast["rate_history"]]
        assert len(history) >= 15
        points, exposure = list(history.points), list(history.minutes)
        rate = sum(points) / sum(exposure)
        if forecast["model"] == "role_rate_negative_binomial":
            mean = rate * minutes
            fano = max(1.0, sum((y - rate * m) ** 2 for y, m in zip(points, exposure)) / sum(rate * m for m in exposure)) if rate > 0 else 1.0
        else:
            mean = sum(points) / len(points)
            variance = sum((y - mean) ** 2 for y in points) / (len(points) - 1)
            fano = max(1.0, variance / mean) if mean > 0 else 1.0
        assert abs(mean - forecast["conditional_point_mean"]) < 1e-8
        assert abs(fano - forecast["conditional_fano"]) < 1e-8
    parameters = {(r["game_id"], r["player_id"], r["model"]): r for r in fitted}
    predictions = json.loads((OUT / "predictions.json").read_text())
    for row in predictions:
        forecast = parameters[row["game_id"], row["player_id"], row["model"]]
        mean, fano, threshold = forecast["conditional_point_mean"], forecast["conditional_fano"], row["threshold"]
        expected = 0.0 if mean == 0 else float(gammainc(threshold, mean)) if fano <= 1 + 1e-12 else float(betainc(threshold, mean / (fano - 1), 1 - 1 / fano))
        assert abs(expected - row["conditional_stat_probability"]) < 1e-10
        p = row["playing_probability"]
        assert abs(row["yes_payout_lower_bound"] - p * expected) < 1e-10
        assert abs(row["no_payout_lower_bound"] - p * (1 - expected)) < 1e-10
        assert row["decision"] + 60 <= row["entry"] < pd.Timestamp(forecast["start"]).timestamp()
    result = {"status": "passed", "role_rate_forecasts": len(fitted), "quoted_threshold_predictions": len(predictions), "checks": ["independent past-role reconstruction", "conditional active-set minute caps", "latest eligible rate history", "special-function discrete tails", "separate side payout bounds", "strict pregame entry"], "limitations": "Probability assumptions remain statistical estimates; payout lower bounds are not profit guarantees."}
    (OUT / "model_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
