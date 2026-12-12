"""Prior-player strengths plus as-of expected roles and official status updates."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT, parse_pdf
from scripts.nba_injury_player_inputs import CLUBS, boxes, game_table, name_key


def allocate(weights):
    active = {p: float(w) for p, w in weights.items() if w > 0}
    if len(active) < 5:
        raise ValueError("Fewer than five positive expected players")
    result, remaining = {}, 240.0
    while active:
        total = sum(active.values())
        proposed = {p: remaining * w / total for p, w in active.items()}
        capped = [p for p, value in proposed.items() if value > 48 + 1e-10]
        if not capped:
            result.update(proposed)
            break
        for player in capped:
            result[player] = 48.0
            remaining -= 48
            del active[player]
    if abs(sum(result.values()) - 240) > 1e-7 or max(result.values()) > 48 + 1e-7:
        raise ValueError("Invalid expected minute allocation")
    return result


def target_rows(report, game):
    return [r for r in report["rows"] if r["game_date"] == game["game_date"] and r["matchup"] == game["matchup"]]


def complete_teams(report, game):
    submitted = {CLUBS[r["team"]] for r in report["teams"] if r["game_date"] == game["game_date"] and r["matchup"] == game["matchup"] and r["submission"] == "submitted"}
    return {game["home"], game["away"]} <= submitted


def contexts(frame, game, decision, reports):
    past = frame[frame.known < decision]
    identities = past.groupby("name_key").athlete_id.unique().to_dict()
    listed = defaultdict(set)
    statuses = []
    for report in reports:
        state = {}
        for row in target_rows(report, game):
            ids = identities.get(name_key(row["name"], surname_first=True), [])
            if len(ids) == 1:
                club = CLUBS[row["team"]]
                listed[club].add(ids[0])
                state[club, ids[0]] = row["status"]
        statuses.append(state)
    result = {}
    for club in (game["home"], game["away"]):
        team = past[past.team == club]
        last_games = team.groupby("game_id").start.max().sort_values(ascending=False).head(10).index.tolist()
        if len(last_games) < 10:
            raise ValueError("Insufficient prior team role history")
        recent = team[team.game_id.isin(last_games)]
        roster = set(team[team.game_id == last_games[0]].athlete_id) | listed[club]
        players = {}
        for player in sorted(roster):
            observations = recent[(recent.athlete_id == player) & recent.minutes.notna()]
            played = observations[observations.minutes > 0]
            players[player] = {"observed_games": len(observations), "played_games": len(played), "mean_minutes_when_played": min(48.0, float(played.minutes.mean())) if len(played) else 0.0, "prior_playing_frequency": len(played) / len(observations) if len(observations) else 0.0, "source_game_ids": sorted(observations.game_id.tolist()), "latest_known": observations.known.max().isoformat() if len(observations) else None}
        result[club] = players
    return result, statuses


def margin(context, statuses, probabilities, strength, game):
    total, details = strength["intercept"], {}
    for club, sign in ((game["home"], 1), (game["away"], -1)):
        weights, players = {}, {}
        for player, role in context[club].items():
            status = statuses.get((club, player))
            chance = probabilities[status]["beta11_mean"] if status else role["prior_playing_frequency"]
            weights[player] = chance * role["mean_minutes_when_played"]
            players[player] = dict(role, status=status, playing_probability=chance)
        minutes = allocate(weights)
        for player, role in players.items():
            role["expected_minutes"] = minutes.get(player, 0.0)
            role["strength"] = strength["coef"].get(player, 0.0)
            total += sign * role["expected_minutes"] * role["strength"] / 48
        details[club] = players
    return float(total), details


def main():
    spec = json.loads(Path("experiments/specs/nba_injury_v1.json").read_text())
    strength = json.loads((OUT / "player_strengths.json").read_text())
    calibration = json.loads((OUT / "calibration_inputs.json").read_text())
    source = json.loads((OUT / "report_inputs.json").read_text())
    candidates = json.loads((OUT / "player_input_audit.json").read_text())["matched_transitions"]
    frame, _ = boxes()
    games = {r["game_id"]: r for r in game_table(frame)}
    probabilities = calibration["probabilities"]
    older_reports = [parse_pdf(p, m) for p, m in RawStore().iter_records("nba_injury_calibration_v1") if m.get("http_status") == 200]
    eligible_ids = {r["game_id"] for r in calibration["labels"]}
    errors, excluded = [], Counter()
    for game_id in sorted(eligible_ids):
        game = games[game_id]
        available = [r for r in older_reports if pd.Timestamp(r["report_time"]) < pd.Timestamp(game["start"]) and complete_teams(r, game)]
        if not available:
            excluded["calibration_incomplete_submissions"] += 1
            continue
        report = max(available, key=lambda r: r["report_time"])
        decision = pd.Timestamp(report["report_time"]) + pd.Timedelta(minutes=15)
        if decision >= pd.Timestamp(game["start"]):
            excluded["calibration_timing"] += 1
            continue
        context, states = contexts(frame, game, decision, [report])
        estimate, _ = margin(context, states[0], probabilities, strength, game)
        actual = frame[frame.game_id == game_id]
        home = int(actual[actual.home_away == "home"].team_score.iloc[0])
        away = int(actual[actual.home_away == "away"].team_score.iloc[0])
        errors.append({"game_id": game_id, "report_time": report["report_time"], "predicted_margin": estimate, "actual_margin": home - away, "error": home - away - estimate})
    if len(errors) < 20:
        raise ValueError("Insufficient earlier game uncertainty calibration")
    bias = float(np.mean([r["error"] for r in errors]))
    sigma = max(10.0, float(np.std([r["error"] for r in errors], ddof=1)))
    report_lookup = {r["report_time"]: r for r in source["reports"]}
    grouped = defaultdict(list)
    for candidate in candidates:
        grouped[candidate["game_id"]].append(candidate)
    forecasts = []
    for game_id, changes in sorted(grouped.items()):
        trigger = min(changes, key=lambda r: r["assumed_available"])
        changes = [r for r in changes if r["assumed_available"] == trigger["assumed_available"]]
        game = games[game_id]
        reports = [report_lookup[trigger["earlier_report"]], report_lookup[trigger["report_time"]]]
        if not all(complete_teams(r, game) for r in reports):
            excluded["evaluation_incomplete_submissions"] += 1
            continue
        decision = pd.Timestamp(trigger["assumed_available"])
        context, states = contexts(frame, game, decision, reports)
        if any(context[r["club"]].get(r["player_id"], {}).get("observed_games", 0) < 3 for r in changes):
            excluded["changed_player_role_history"] += 1
            continue
        for model, state in (("availability_updated", states[1]), ("earlier_report_control", states[0])):
            estimate, roles = margin(context, state, probabilities, strength, game)
            forecasts.append(dict(game, model=model, decision=decision.isoformat(), report_day=trigger["report_time"][:10], earlier_report=trigger["earlier_report"], later_report=trigger["report_time"], raw_margin=estimate, calibrated_margin=estimate + bias, sigma=sigma, home_probability=float(ndtr((estimate + bias) / sigma)), roles=roles, changed_player_ids=[r["player_id"] for r in changes]))
    result = {"forecasts": forecasts, "calibration": {"games": len(errors), "bias": bias, "sigma": sigma, "errors": errors, "scope": "Same earlier fitting period estimates status probabilities and residual uncertainty; not prequential validation"}, "excluded": dict(excluded), "scope": spec["scope"]}
    (OUT / "forecasts.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"calibration_games": len(errors), "bias": bias, "sigma": sigma, "evaluation_games": len(forecasts) // 2, "forecasts": len(forecasts), "excluded": dict(excluded)}))


if __name__ == "__main__":
    main()
