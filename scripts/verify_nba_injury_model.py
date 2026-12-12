"""Independent past-role reconstruction and capped-minute root solve."""

import json
import math
from collections import Counter, defaultdict
from statistics import mean, stdev

import pandas as pd

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT, parse_pdf
from scripts.nba_injury_player_inputs import CLUBS, boxes, game_table, name_key


def projected(frame, game, decision, reports, selected, probabilities, strength):
    past = frame[frame.start + pd.Timedelta(hours=48) < decision]
    names = defaultdict(set)
    for identity, name in zip(past.athlete_id, past.name_key):
        names[name].add(identity)
    named, states = defaultdict(set), []
    for report in reports:
        state = {}
        for row in report["rows"]:
            if row["game_date"] != game["game_date"] or row["matchup"] != game["matchup"]:
                continue
            ids = names[name_key(row["name"], surname_first=True)]
            if len(ids) == 1:
                player = next(iter(ids)); club = CLUBS[row["team"]]
                named[club].add(player); state[club, player] = row["status"]
        states.append(state)
    predicted, output = strength["intercept"], {}
    for club, direction in ((game["home"], 1), (game["away"], -1)):
        history = past[past.team == club]
        tips = dict(zip(history.game_id, history.start))
        last = sorted(tips, key=lambda key: tips[key], reverse=True)[:10]
        assert len(last) == 10
        roster = set(history[history.game_id == last[0]].athlete_id) | named[club]
        roles, weights = {}, {}
        for player in roster:
            observed = history[(history.game_id.isin(last)) & (history.athlete_id == player) & history.minutes.notna()]
            positive = [float(v) for v in observed.minutes if v > 0]
            typical = min(48.0, mean(positive)) if positive else 0.0
            status = states[selected].get((club, player))
            chance = probabilities[status] if status else len(positive) / len(observed) if len(observed) else 0.0
            weights[player] = typical * chance
            roles[player] = {"observed_games": len(observed), "mean_minutes_when_played": typical, "playing_probability": chance, "status": status, "source_game_ids": sorted(observed.game_id.tolist())}
        positive = [w for w in weights.values() if w > 0]
        assert len(positive) >= 5
        lower, upper = 0.0, 240 / min(positive)
        for _ in range(100):
            middle = (lower + upper) / 2
            if sum(min(48, middle * w) for w in weights.values()) < 240:
                lower = middle
            else:
                upper = middle
        for player, role in roles.items():
            minutes = min(48.0, upper * weights[player])
            role["expected_minutes"] = minutes
            predicted += direction * minutes * strength["coef"].get(player, 0) / 48
        output[club] = roles
    return predicted, output


def main():
    calibration = json.loads((OUT / "calibration_inputs.json").read_text())
    strengths = json.loads((OUT / "player_strengths.json").read_text())
    fitted = json.loads((OUT / "forecasts.json").read_text())
    inputs = json.loads((OUT / "report_inputs.json").read_text())
    frame, _ = boxes()
    games = {r["game_id"]: r for r in game_table(frame)}
    counts, played = Counter(), Counter()
    for row in calibration["labels"]:
        assert pd.Timestamp(row["label_available"]) < pd.Timestamp(calibration["cutoff"])
        counts[row["status"]] += 1; played[row["status"]] += row["played"]
    probabilities = {status: (played[status] + 1) / (n + 2) for status, n in counts.items()}
    assert all(abs(value - calibration["probabilities"][status]["beta11_mean"]) < 1e-14 for status, value in probabilities.items())
    older = [parse_pdf(p, m) for p, m in RawStore().iter_records("nba_injury_calibration_v1") if m["http_status"] == 200]
    errors = []
    for error in fitted["calibration"]["errors"]:
        game = games[error["game_id"]]
        report = next(r for r in older if r["report_time"] == error["report_time"])
        decision = pd.Timestamp(report["report_time"]) + pd.Timedelta(minutes=15)
        expected, _ = projected(frame, game, decision, [report], 0, probabilities, strengths)
        assert abs(expected - error["predicted_margin"]) < 1e-9
        actual = frame[frame.game_id == game["game_id"]]
        margin = actual[actual.home_away == "home"].team_score.iloc[0] - actual[actual.home_away == "away"].team_score.iloc[0]
        errors.append(float(margin - expected))
    bias, sigma = mean(errors), max(10.0, stdev(errors))
    assert abs(bias - fitted["calibration"]["bias"]) < 1e-10
    assert abs(sigma - fitted["calibration"]["sigma"]) < 1e-10
    lookup = {r["report_time"]: r for r in inputs["reports"]}
    for forecast in fitted["forecasts"]:
        reports = [lookup[forecast["earlier_report"]], lookup[forecast["later_report"]]]
        decision = pd.Timestamp(forecast["decision"])
        assert decision == pd.Timestamp(forecast["later_report"]) + pd.Timedelta(minutes=15)
        assert decision + pd.Timedelta(hours=1) < pd.Timestamp(forecast["start"])
        expected, roles = projected(frame, games[forecast["game_id"]], decision, reports, int(forecast["model"] == "availability_updated"), probabilities, strengths)
        assert abs(expected - forecast["raw_margin"]) < 1e-9
        for club in roles:
            assert set(roles[club]) == set(forecast["roles"][club])
            assert abs(sum(r["expected_minutes"] for r in roles[club].values()) - 240) < 1e-8
            for player, role in roles[club].items():
                exported = forecast["roles"][club][player]
                assert role["source_game_ids"] == exported["source_game_ids"]
                assert forecast["game_id"] not in role["source_game_ids"]
                for key in ("observed_games", "mean_minutes_when_played", "playing_probability", "expected_minutes"):
                    assert abs(role[key] - exported[key]) < 1e-8
                assert role["status"] == exported["status"]
        probability = 0.5 * (1 + math.erf((expected + bias) / (sigma * math.sqrt(2))))
        assert abs(probability - forecast["home_probability"]) < 1e-12
    result = {"status": "passed", "status_calibration_labels": len(calibration["labels"]), "uncertainty_games": len(errors), "independently_reconstructed_forecasts": len(fitted["forecasts"]), "checks": ["past-only roles", "no current realized lineup/minutes", "independent 240-minute capped root solve", "earlier status calibration", "normal forecast arithmetic"], "limitations": "Eight-day fitting period is reused for status and residual fitting; this is not independent prequential validation or proof of original delivery."}
    (OUT / "model_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
