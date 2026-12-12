"""Prior-result-only Elo snapshots and delayed NBA series decision states."""

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import pandas as pd

from scripts.kalshi_nba_series_model import OUT, catalog

SPEC = Path("experiments/specs/nba_series_v1.json")
GAMES = Path("data/derived/nba_research_v2/pregame_with_playoffs.csv")


def load_games():
    frame = pd.read_csv(GAMES, dtype={"game_id": str})
    frame["date"] = pd.to_datetime(frame.date, utc=True)
    frame["available"] = frame.date + pd.Timedelta(hours=36)
    if frame.game_id.duplicated().any():
        raise ValueError("Duplicate source games")
    return frame.sort_values(["available", "game_id"]).reset_index(drop=True)


def rating_snapshots(games, cutoffs, parameters):
    """Advance scores only once their assumed receipt time has arrived."""
    ordered = list(games.sort_values(["available", "game_id"]).itertuples(index=False))
    ratings, snapshots = {}, {}
    index, season = 0, None
    for cutoff in sorted(set(cutoffs)):
        while index < len(ordered) and ordered[index].available.timestamp() <= cutoff:
            game = ordered[index]
            index += 1
            if not (math.isfinite(game.home_score) and math.isfinite(game.away_score)):
                continue
            if season is not None and game.season != season:
                ratings = {
                    t: parameters["initial"]
                    + parameters["season_regression"] * (r - parameters["initial"])
                    for t, r in ratings.items()
                }
            season = game.season
            home, away = game.home_team, game.away_team
            rh, ra = (
                ratings.get(home, parameters["initial"]),
                ratings.get(away, parameters["initial"]),
            )
            advantage = parameters["home_advantage"] * (1 - int(game.neutral_site))
            p = 1 / (1 + 10 ** (-(rh - ra + advantage) / parameters["scale"]))
            margin = game.home_score - game.away_score
            if margin == 0:
                raise ValueError("Tied NBA game in strength history")
            mov = min(2, (abs(margin) + 3) ** 0.65 / (5 + 0.004 * abs(rh - ra)))
            delta = parameters["k"] * mov * (int(margin > 0) - p)
            ratings[home], ratings[away] = rh + delta, ra - delta
        snapshots[cutoff] = dict(ratings)
    return snapshots


def series_decisions(series, teams):
    """Future scores cannot affect past states; terminal states get no entry."""
    ordered = series.sort_values(["date", "game_id"])
    first = ordered.iloc[0]
    host = first.home_team
    dates = [int(first.date.timestamp()) - 86400]
    dates += [int(t.timestamp()) for t in ordered.available]
    states = []
    for cutoff in dates:
        known = ordered[ordered.available <= pd.Timestamp(cutoff, unit="s", tz="UTC")]
        wins = [0, 0]
        for game in known.itertuples():
            winner = game.home_team if game.home_score > game.away_score else game.away_team
            wins[teams.index(winner)] += 1
        if max(wins) >= 4:
            continue
        states.append(
            {
                "decision": cutoff,
                "wins": wins,
                "known_game_ids": known.game_id.tolist(),
                "first_home_team": host,
                "phase": "preseries" if not len(known) else "updated",
            }
        )
    return states


def prepare():
    spec = json.loads(SPEC.read_text())
    games = load_games()
    audit = json.loads((OUT / "contract_audit.json").read_text())
    markets = catalog()
    groups = defaultdict(list)
    for contract in audit["admitted"]:
        key = (contract["season"], tuple(sorted(contract["teams"])))
        groups[key].append(contract)
    events, rejected = [], []
    for (season, pair), contracts in sorted(groups.items()):
        series = games[
            (games.season == season)
            & games.phase.eq("playoffs")
            & games.home_team.isin(pair)
            & games.away_team.isin(pair)
        ].sort_values(["date", "game_id"])
        if series.empty:
            raise ValueError("Audited games missing")
        host, visitor = series.iloc[0].home_team, series.iloc[0].away_team
        expected = [host, host, visitor, visitor, host, visitor, host][: len(series)]
        if series.neutral_site.astype(bool).any() or series.home_team.tolist() != expected:
            rejected.append(
                {"season": season, "teams": pair, "reason": "neutral_or_conflicting_home_schedule"}
            )
            continue
        canonical = str(season) + ":" + ":".join(pair)
        states = series_decisions(series, list(pair))
        for c in contracts:
            c["teams"] = list(pair)
        events.append(
            {
                "event": canonical,
                "season": season,
                "teams": list(pair),
                "contracts": contracts,
                "decisions": states,
            }
        )
    cutoffs = [s["decision"] for e in events for s in e["decisions"]]
    snapshots = rating_snapshots(games, cutoffs, spec["elo"])
    for event in events:
        first = event["decisions"][0]["decision"]
        frozen = [snapshots[first].get(t, spec["elo"]["initial"]) for t in event["teams"]]
        for state in event["decisions"]:
            state["updated_ratings"] = [
                snapshots[state["decision"]].get(t, spec["elo"]["initial"]) for t in event["teams"]
            ]
            state["frozen_ratings"] = frozen
    # Do not use the audited terminal scores as predictors.
    for event in events:
        for c in event["contracts"]:
            c.pop("final_score", None)
            c.pop("game_ids", None)
    return events, markets, rejected


def main():
    events, _, rejected = prepare()
    data = {
        "events": events,
        "rejected": rejected,
        "games_sha256": hashlib.sha256(GAMES.read_bytes()).hexdigest(),
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
    }
    (OUT / "decision_inputs.json").write_text(json.dumps(data, indent=2) + "\n")
    print(
        json.dumps(
            {
                "series": len(events),
                "contracts": sum(len(e["contracts"]) for e in events),
                "decisions": sum(len(e["decisions"]) for e in events),
                "rejected": rejected,
            }
        )
    )


if __name__ == "__main__":
    main()
