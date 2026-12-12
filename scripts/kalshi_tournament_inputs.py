"""Pre-round decisions from only complete delayed bracket states."""

import hashlib
import json
from pathlib import Path

from scripts.audit_championship_inputs import OUT as TITLE_OUT
from scripts.kalshi_championship_model import (
    BRACKETS,
    championship_probabilities,
    known_series,
    load_brackets,
)
from scripts.kalshi_nba_series_inputs import GAMES, load_games, rating_snapshots

OUT = Path("reports/kalshi/tournament_rounds_v1")
SPEC = Path("experiments/specs/tournament_rounds_v1.json")


def round_candidates(playoffs):
    opening = int(playoffs.date.min().timestamp()) - 86400
    candidates = [
        {
            "decision": opening,
            "round": 1,
            "completed_series": 0,
            "next_game_start": int(playoffs.date.min().timestamp()),
        }
    ]
    rejected, seen = [], set()
    for at in sorted(playoffs.available.unique()):
        cutoff = int(at.timestamp())
        states = known_series(playoffs, cutoff)
        complete = sum(max(s["wins"].values()) == 4 for s in states.values())
        if complete not in (8, 12, 14) or complete in seen:
            continue
        if any(max(s["wins"].values()) < 4 for s in states.values()):
            continue
        seen.add(complete)
        future = playoffs[playoffs.available.map(lambda t, d=cutoff: t.timestamp() > d)]
        if future.empty:
            continue
        # Future scores/participants never enter the forecast. Actual next tip
        # supplies only an execution exclusion bound, not a forecast feature.
        start = int(future.date.min().timestamp())
        candidate = {
            "decision": cutoff,
            "round": {8: 2, 12: 3, 14: 4}[complete],
            "completed_series": complete,
            "next_game_start": start,
        }
        if cutoff + 3600 >= start:
            rejected.append(dict(candidate, reason="no_delayed_entry_before_next_round_game"))
        else:
            candidates.append(candidate)
    for completed, number in ((8, 2), (12, 3), (14, 4)):
        if completed not in seen:
            rejected.append(
                {
                    "round": number,
                    "completed_series": completed,
                    "reason": "no_clean_delayed_state_before_round_overlap",
                }
            )
    return candidates, rejected


def main():
    spec = json.loads(SPEC.read_text())
    games, brackets = load_games(), load_brackets()
    audits = json.loads((TITLE_OUT / "input_audit.json").read_text())["seasons"]
    plans, cutoffs = [], []
    for audit in audits:
        playoffs = games[(games.season == audit["season"]) & games.phase.eq("playoffs")]
        candidates, rejected = round_candidates(playoffs)
        plans.append((audit, playoffs, candidates, rejected))
        cutoffs.extend(r["decision"] for r in candidates)
    ratings = rating_snapshots(games, cutoffs, spec["elo"])
    events = []
    for audit, playoffs, candidates, rejected in plans:
        opening = candidates[0]["decision"]
        decisions = []
        for candidate in candidates:
            cutoff = candidate["decision"]
            states = known_series(playoffs, cutoff)
            probabilities = {
                model: championship_probabilities(
                    brackets[str(audit["season"])],
                    ratings[opening] if model == "frozen_opening_elo" else ratings[cutoff],
                    states,
                    spec["elo"],
                    fair=model == "fair_games_control",
                )
                for model in spec["models"]
            }
            decisions.append(
                {
                    **candidate,
                    "probabilities": probabilities,
                    "known_game_ids": playoffs[
                        playoffs.available.map(lambda t, d=cutoff: t.timestamp() <= d)
                    ].game_id.tolist(),
                }
            )
        events.append(
            {
                "season": audit["season"],
                "event": f"NBA-ROUND-TITLE:{audit['season']}",
                "contracts": audit["contracts"],
                "decisions": decisions,
                "rejected_rounds": rejected,
            }
        )
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "events": events,
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (SPEC, GAMES, BRACKETS, TITLE_OUT / "input_audit.json")
        },
    }
    (OUT / "decision_inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "seasons": len(events),
                "admitted_rounds": sum(len(e["decisions"]) for e in events),
                "overlap_rejections": sum(len(e["rejected_rounds"]) for e in events),
            }
        )
    )


if __name__ == "__main__":
    main()
