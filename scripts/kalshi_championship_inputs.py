"""Build delayed title forecasts without reading unavailable game results."""

import hashlib
import json

from scripts.audit_championship_inputs import OUT, SPEC
from scripts.kalshi_championship_model import (
    BRACKETS,
    championship_probabilities,
    known_series,
    load_brackets,
)
from scripts.kalshi_nba_series_inputs import GAMES, load_games, rating_snapshots
from scripts.kalshi_winner_qualification import catalog


def prepare():
    spec = json.loads(SPEC.read_text())
    games = load_games()
    audits = json.loads((OUT / "input_audit.json").read_text())["seasons"]
    brackets = load_brackets()
    markets, _ = catalog()
    cutoffs, plans = [], []
    for audit in audits:
        season = audit["season"]
        playoffs = games[(games.season == season) & games.phase.eq("playoffs")]
        decisions = sorted({int(t.timestamp()) for t in playoffs.available})
        opening = int(playoffs.date.min().timestamp()) - 86400
        cutoffs.extend([opening, *decisions])
        plans.append((audit, playoffs, decisions, opening))
    ratings = rating_snapshots(games, cutoffs, spec["elo"])
    events = []
    for audit, playoffs, decisions, opening in plans:
        season = audit["season"]
        states = []
        for decision in decisions:
            known = known_series(playoffs, decision)
            probabilities = {}
            for model in spec["models"]:
                strength = ratings[opening] if model == "frozen_opening_elo" else ratings[decision]
                probabilities[model] = championship_probabilities(
                    brackets[str(season)],
                    strength,
                    known,
                    spec["elo"],
                    fair=model == "fair_games_control",
                )
            if max(probabilities["fair_games_control"].values()) >= 1 - 1e-12:
                continue
            states.append(
                {
                    "decision": decision,
                    "probabilities": probabilities,
                    "known_game_ids": playoffs[
                        playoffs.available.map(lambda t, d=decision: t.timestamp() <= d)
                    ].game_id.tolist(),
                }
            )
        events.append(
            {
                "event": f"NBA-TITLE:{season}",
                "season": season,
                "contracts": audit["contracts"],
                "decisions": states,
            }
        )
    return events, markets


def main():
    events, _ = prepare()
    data = {
        "events": events,
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (GAMES, BRACKETS, SPEC, OUT / "input_audit.json")
        },
    }
    (OUT / "decision_inputs.json").write_text(json.dumps(data, indent=2) + "\n")
    print(
        json.dumps(
            {
                "seasons": len(events),
                "contracts": sum(len(e["contracts"]) for e in events),
                "decisions": sum(len(e["decisions"]) for e in events),
            }
        )
    )


if __name__ == "__main__":
    main()
