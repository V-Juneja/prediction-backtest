"""Earlier report-status participation labels, censored at the first study decision."""

import json
from collections import Counter, defaultdict

import pandas as pd

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT, parse_pdf
from scripts.nba_injury_player_inputs import CLUBS, boxes, game_table, name_key


def main():
    cutoff = pd.Timestamp("2026-01-01T20:15:00Z")
    frame, hashes = boxes()
    lookup = {(r["game_date"], r["matchup"]): r for r in game_table(frame)}
    known = frame[frame.known < cutoff]
    identities = known.groupby("name_key").athlete_id.unique().to_dict()
    records = list(RawStore().iter_records("nba_injury_calibration_v1"))
    reports = [parse_pdf(p, m) for p, m in records if m.get("http_status") == 200]
    if len(reports) != 8:
        raise ValueError("Registered eight-report calibration cohort incomplete")
    labels, excluded, seen = [], Counter(), set()
    for report in reports:
        for row in report["rows"]:
            game = lookup.get((row["game_date"], row["matchup"]))
            if game is None or pd.Timestamp(game["start"]) + pd.Timedelta(hours=48) >= cutoff:
                excluded["missing_or_not_yet_known_game"] += 1
                continue
            if pd.Timestamp(report["report_time"]) >= pd.Timestamp(game["start"]):
                excluded["report_not_pregame"] += 1
                continue
            ids = identities.get(name_key(row["name"], surname_first=True), [])
            if len(ids) != 1:
                excluded["unknown_or_ambiguous_player"] += 1
                continue
            key = game["game_id"], ids[0]
            if key in seen:
                excluded["duplicate_player_game_report"] += 1
                continue
            club = CLUBS[row["team"]]
            if club not in (game["home"], game["away"]):
                raise ValueError("Calibration team/game mismatch")
            team_box = known[(known.game_id == game["game_id"]) & (known.team == club)]
            player_box = team_box[team_box.athlete_id == ids[0]]
            if team_box.minutes.sum() < 230 or (len(player_box) and player_box.minutes.isna().any()):
                excluded["uncertified_participation_label"] += 1
                continue
            seen.add(key)
            played = bool(len(player_box) and player_box.minutes.iloc[0] > 0)
            labels.append(dict(row, **game, player_id=ids[0], played=played, report_time=report["report_time"], report_sha256=report["source_sha256"], label_available=(pd.Timestamp(game["start"]) + pd.Timedelta(hours=48)).isoformat(), absent_final_box=player_box.empty))
    counts = defaultdict(lambda: [0, 0])
    for row in labels:
        counts[row["status"]][0] += 1
        counts[row["status"]][1] += row["played"]
    probabilities = {status: {"observations": n, "played": yes, "beta11_mean": (yes + 1) / (n + 2)} for status, (n, yes) in counts.items()}
    result = {"cutoff": cutoff.isoformat(), "labels": labels, "probabilities": probabilities, "excluded": dict(excluded), "report_sha256": [r["source_sha256"] for r in reports], "box_source_sha256": hashes, "scope": "Prior participation calibration only; Out-to-play reversal risk is retained and every status uses the same Beta(1,1) estimator."}
    (OUT / "calibration_inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"labels": len(labels), "games": len({r["game_id"] for r in labels}), "probabilities": probabilities, "excluded": dict(excluded)}))


if __name__ == "__main__":
    main()
