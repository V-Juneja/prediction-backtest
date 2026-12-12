"""Check seed/source-game consistency and normal title settlement labels."""

import hashlib
import json
from pathlib import Path

from scripts.kalshi_championship_model import (
    BRACKETS,
    ORDER,
    championship_probabilities,
    known_series,
    load_brackets,
)
from scripts.kalshi_nba_series_inputs import GAMES, load_games
from scripts.kalshi_nba_series_model import NAMES
from scripts.kalshi_winner_qualification import catalog, parse

OUT = Path("reports/kalshi/championship_progression_v1")
SPEC = Path("experiments/specs/championship_progression_v1.json")


def main():
    spec = json.loads(SPEC.read_text())
    games = load_games()
    markets, hashes = catalog()
    definitions = json.loads(
        Path("reports/kalshi/implication_catalog_v1/event_definitions.json").read_text()
    )
    rows = []
    for year, bracket in sorted(load_brackets().items()):
        season = int(year)
        playoffs = games[(games.season == season) & games.phase.eq("playoffs")]
        initial_pairs = []
        for conf, seeds in bracket["conferences"].items():
            for i in range(0, 8, 2):
                a, b = [seeds[str(s)] for s in ORDER[i : i + 2]]
                series = playoffs[
                    playoffs.home_team.isin([a, b]) & playoffs.away_team.isin([a, b])
                ].sort_values(["date", "game_id"])
                if series.empty or series.iloc[0].home_team != a:
                    raise ValueError("Opening seed/first-host history disagreement")
                initial_pairs.append(
                    {"conference": conf, "teams": [a, b], "first_game_id": series.iloc[0].game_id}
                )
        states = known_series(playoffs, playoffs.available.max().timestamp())
        p = championship_probabilities(bracket, {}, states, spec["elo"], fair=True)
        champion = max(p, key=p.get)
        if p[champion] < 1 - 1e-10:
            raise ValueError("Incomplete observed title path")
        contracts = []
        for ticker, market in sorted(markets.items()):
            c = parse(market, definitions)
            if c is None or c["role"] != "league_winner" or c["season"] != season:
                continue
            code = {"NYK": "NY", "SAS": "SA", "GSW": "GS"}.get(c["team_code"], c["team_code"])
            if code not in p:
                continue
            names = {name.casefold(): value for name, value in NAMES.items()}
            if names.get(c["team"]) != code:
                raise ValueError("Title contract team text/code conflict")
            if market.get("result") not in ("yes", "no") or (market["result"] == "yes") != (
                code == champion
            ):
                raise ValueError("Normal title outcome differs from source games")
            contracts.append({"ticker": ticker, "team": code})
        if len(contracts) != 16:
            raise ValueError("Expected sixteen playoff-team title contracts")
        rows.append(
            {
                "season": season,
                "opening_pairs": initial_pairs,
                "contracts": contracts,
                "observed_champion": champion,
                "playoff_games": len(playoffs),
                "known_series_at_end": len(states),
                "bracket_raw_sha256": bracket["raw_sha256"],
            }
        )
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "seasons": rows,
        "source_catalog_sha256": hashes,
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (GAMES, BRACKETS, SPEC)
        },
        "scope": "Opening bracket and observed normal payoff audit only; no price replay or original-publication authentication",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {"seasons": len(rows), "title_contracts": sum(len(r["contracts"]) for r in rows)}
        )
    )


if __name__ == "__main__":
    main()
