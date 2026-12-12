"""Independently check result timing, probability mass and eliminated teams."""

import hashlib
import json
import math

import pandas as pd

from scripts.kalshi_tournament_inputs import OUT


def main():
    path = OUT / "decision_inputs.json"
    data = json.loads(path.read_text())
    games = pd.read_csv(
        "data/derived/nba_research_v2/pregame_with_playoffs.csv", dtype={"game_id": str}
    )
    games["available_check"] = pd.to_datetime(games.date, utc=True) + pd.Timedelta(hours=36)
    for filename, digest in data["supporting_file_sha256"].items():
        from pathlib import Path

        if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != digest:
            raise ValueError("Tournament source changed")
    checked = 0
    for event in data["events"]:
        source = games[(games.season == event["season"]) & games.phase.eq("playoffs")].sort_values(
            ["available_check", "game_id"]
        )
        teams = {c["team"] for c in event["contracts"]}
        for state in event["decisions"]:
            cutoff = pd.Timestamp(state["decision"], unit="s", tz="UTC")
            known = source[source.available_check <= cutoff]
            if state["known_game_ids"] != known.game_id.tolist():
                raise ValueError("Future or missing known game in title state")
            series = {}
            for g in known.itertuples():
                pair = tuple(sorted([g.home_team, g.away_team]))
                wins = series.setdefault(pair, {t: 0 for t in pair})
                winner = g.home_team if g.home_score > g.away_score else g.away_team
                wins[winner] += 1
            completed = sum(max(w.values()) == 4 for w in series.values())
            if completed != state["completed_series"]:
                raise ValueError("Round completion count conflict")
            if state["round"] > 1 and (
                completed != {2: 8, 3: 12, 4: 14}[state["round"]]
                or any(max(w.values()) < 4 for w in series.values())
            ):
                raise ValueError("Partial prior round admitted")
            future = source[source.available_check > cutoff]
            next_tip = int(pd.to_datetime(future.date, utc=True).min().timestamp())
            if next_tip != state["next_game_start"] or state["decision"] + 3600 >= next_tip:
                raise ValueError("Entry not strictly before next round")
            eliminated = set()
            for pair, wins in series.items():
                if max(wins.values()) == 4:
                    eliminated.update(t for t in pair if wins[t] < 4)
            for probabilities in state["probabilities"].values():
                if set(probabilities) != teams or any(
                    not math.isfinite(p) or not -1e-12 <= p <= 1 + 1e-12
                    for p in probabilities.values()
                ):
                    raise ValueError("Invalid title probability vector")
                if abs(sum(probabilities.values()) - 1) > 1e-9:
                    raise ValueError("Title mass not one")
                if any(abs(probabilities[t]) > 1e-10 for t in eliminated):
                    raise ValueError("Eliminated team retains title probability")
            checked += 1
    result = {
        "status": "passed",
        "decision_states_checked": checked,
        "decision_inputs_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "method": "Independent source-score availability and eliminated-team enumeration; finite normalized vectors",
        "scope": "Internal as-of consistency, not authentication of original final-result receipt timestamps",
    }
    (OUT / "forecast_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
