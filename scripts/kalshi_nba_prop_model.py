"""Fixed points-per-minute forecasts, before threshold or entry-price selection."""

import io
import json
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

from pp.data.store import RawStore
from scripts.kalshi_nba_injury_model import complete_teams, contexts
from scripts.nba_injury_player_inputs import boxes, game_table
from scripts.nba_prop_probability import expected_minutes

OUT = Path("reports/kalshi/nba_props_v1")
SPEC = Path("experiments/specs/nba_props_v1.json")


def point_boxes():
    frame, hashes = boxes()
    parts = []
    for payload, meta in RawStore().iter_records("local_nba_prop_stats_v1"):
        part = pd.read_csv(io.BytesIO(payload))
        part = part[part.athlete_id.notna()].copy()
        part["athlete_id"] = part.athlete_id.map(lambda x: str(int(x)))
        part["game_id"] = part.game_id.map(str)
        parts.append(part)
        hashes.append(meta["sha256"])
    points = pd.concat(parts, ignore_index=True)
    if points.duplicated(["game_id", "athlete_id"]).any():
        raise ValueError("Duplicate point-label rows")
    merged = frame.merge(points, on=["game_id", "athlete_id"], how="left", validate="one_to_one", indicator=True)
    if not merged._merge.eq("both").all():
        raise ValueError("Player boxes lack original point-label membership")
    return merged.drop(columns="_merge"), hashes


def main():
    spec = json.loads(SPEC.read_text())
    frame, hashes = point_boxes()
    calibration = json.loads(Path("reports/kalshi/nba_injury_v1/calibration_inputs.json").read_text())
    reports = json.loads(Path("reports/kalshi/nba_injury_v1/report_inputs.json").read_text())["reports"]
    selected = set(spec["selected_player_ids"])
    games = sorted((g for g in game_table(frame) if spec["evaluation_start"] <= g["game_date"] <= spec["evaluation_end"]), key=lambda r: (r["start"], r["game_id"]))
    forecasts, excluded = [], Counter()
    for game in games:
        decision = pd.Timestamp(game["start"]) - pd.Timedelta(hours=1)
        if decision < pd.Timestamp(calibration["cutoff"]):
            excluded["model_calibration_not_yet_available"] += 1
            continue
        available = [r for r in reports if pd.Timestamp(r["report_time"]) + pd.Timedelta(minutes=15) <= decision and complete_teams(r, game)]
        if not available:
            excluded["no_complete_asof_report"] += 1
            continue
        report = max(available, key=lambda r: r["report_time"])
        context, statuses = contexts(frame, game, decision, [report])
        if set(context[game["home"]]) & set(context[game["away"]]):
            excluded["ambiguous_cross_team_roster"] += 1
            continue
        for club in (game["home"], game["away"]):
            means = {player: role["mean_minutes_when_played"] for player, role in context[club].items()}
            chances = {player: calibration["probabilities"][statuses[0][club, player]]["beta11_mean"] if (club, player) in statuses[0] else role["prior_playing_frequency"] for player, role in context[club].items()}
            try:
                allocation = expected_minutes(means, chances)
            except ValueError:
                excluded["team_conditional_minute_capacity"] += 1
                continue
            for player in selected & set(context[club]):
                role = context[club][player]
                if role["played_games"] < spec["minimum_recent_role_appearances"]:
                    excluded["insufficient_recent_player_role"] += 1
                    continue
                history = frame[(frame.athlete_id == player) & (frame.known < decision) & (frame.start >= decision - pd.Timedelta(days=365)) & (frame.minutes > 0) & frame.points.notna()].sort_values(["start", "game_id"]).tail(30)
                if len(history) < 15:
                    excluded["insufficient_rate_history"] += 1
                    continue
                points, minutes = history.points.to_numpy(), history.minutes.to_numpy()
                if not np.isfinite(points).all() or min(points) < 0:
                    raise ValueError("Invalid older points")
                rate = float(points.sum() / minutes.sum())
                pplay = chances[player]
                conditional_minutes = allocation[player] / pplay if pplay > 0 else 0
                if not 0 <= conditional_minutes <= 48 + 1e-8:
                    raise ValueError("Conditional role exceeds a regulation game")
                residual_fano = max(1.0, float(np.sum((points - rate * minutes) ** 2) / np.sum(rate * minutes))) if rate > 0 else 1.0
                baseline_mean = float(points.mean())
                baseline_fano = max(1.0, float(points.var(ddof=1) / baseline_mean)) if baseline_mean > 0 else 1.0
                prior = [{"game_id": r.game_id, "minutes": float(r.minutes), "points": float(r.points), "known": r.known.isoformat()} for r in history.itertuples()]
                for model, mean, fano in (("role_rate_negative_binomial", rate * conditional_minutes, residual_fano), ("historical_points_control", baseline_mean, baseline_fano)):
                    forecasts.append(dict(game, player_id=player, club=club, model=model, decision=decision.isoformat(), report_time=report["report_time"], assumed_report_available=(pd.Timestamp(report["report_time"]) + pd.Timedelta(minutes=15)).isoformat(), report_sha256=report["source_sha256"], status=statuses[0].get((club, player)), playing_probability=pplay, conditional_minutes=conditional_minutes, conditional_point_mean=mean, conditional_fano=fano, points_per_minute=rate, role=role, rate_history=prior))
    output = {"forecasts": forecasts, "candidate_games": len(games), "forecast_player_games": len(forecasts) // 2, "forecast_games": len({r["game_id"] for r in forecasts}), "excluded": dict(excluded), "source_sha256": hashes, "scope": spec["scope"]}
    (OUT / "forecasts.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({k: v for k, v in output.items() if k not in ("forecasts", "source_sha256")}))


if __name__ == "__main__":
    main()
