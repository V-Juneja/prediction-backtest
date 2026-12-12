"""Separate NBA replication bridge; run with the sports repo Python.

Preserves the v1 feature export and results. Adds 2025 playoff state before
building the 2025/2026 pregame rows; outcomes never enter predictor columns.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pyreadr


def main():
    root = Path("/Users/vj/sports-analysis")
    out = Path("data/derived/nba_research_v2")
    out.mkdir(parents=True, exist_ok=True)
    sources = [
        root / "data/nba_games.csv",
        root / "data/team_box/team_box_2025.rds",
        root / "data/team_box/team_box_2026.rds",
        root / "src/nba_model.py",
    ]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    path = out / "pregame_with_playoffs.csv"
    manifest = out / "MANIFEST.json"
    if path.exists() and manifest.exists():
        old = json.loads(manifest.read_text())
        if (
            old.get("source_files") == hashes
            and old.get("output_sha256") == hashlib.sha256(path.read_bytes()).hexdigest()
        ):
            print("Verified existing replication bridge")
            return
    games = pd.read_csv(sources[0])
    games["game_id"] = games.game_id.astype(str)
    parts = []
    for p in sources[1:3]:
        d = next(iter(pyreadr.read_r(str(p)).values()))
        d = d[d.season_type.eq(3) & d.team_home_away.eq("home")].copy()
        parts.append(
            pd.DataFrame(
                {
                    "game_id": d.game_id.astype(str).str.replace(r"\.0$", "", regex=True),
                    "season": d.season,
                    "date": pd.to_datetime(d.game_date_time, utc=True),
                    "home_team": d.team_abbreviation,
                    "away_team": d.opponent_team_abbreviation,
                    "home_score": d.team_score,
                    "away_score": d.opponent_team_score,
                    "neutral_site": 0,
                }
            )
        )
    post = pd.concat(parts, ignore_index=True)
    postids = set(post.game_id)
    games = pd.concat([games, post], ignore_index=True).drop_duplicates("game_id")
    games["date"] = pd.to_datetime(games.date, utc=True)
    games = games.sort_values(["date", "game_id"]).reset_index(drop=True)
    games["phase"] = games.game_id.map(lambda x: "playoffs" if x in postids else "regular")
    games["home_margin"] = games.home_score - games.away_score
    games["home_win"] = (games.home_margin > 0).astype(int)
    # Schedule-only lookup can be collected against without seeing target outcomes.
    games.loc[
        games.phase.eq("playoffs"), ["game_id", "season", "date", "home_team", "away_team", "phase"]
    ].to_csv(out / "playoff_schedule.csv", index=False)
    spec = importlib.util.spec_from_file_location("local_nba_replication_model", sources[-1])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    features, _ = module.pregame_features(games)
    result = pd.concat([games, features], axis=1)
    if result.columns.duplicated().any():
        raise ValueError("Duplicate bridge columns")
    result.to_csv(path, index=False)
    manifest.write_text(
        json.dumps(
            {
                "source_files": hashes,
                "rows": len(result),
                "postseason_games_added": len(post),
                "output_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "scope": "Reconstructed prior-game features; separate 2025 replication export, not a new untouched holdout",
            },
            indent=2,
        )
    )
    print("Exported", len(result), "replication rows")


if __name__ == "__main__":
    main()
