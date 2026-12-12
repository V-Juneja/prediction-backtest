"""Read-only bridge to local sports repo; run with its pyreadr-enabled Python."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pyreadr


def main():
    root = Path("/Users/vj/sports-analysis")
    out = Path("data/derived/nba_research")
    out.mkdir(parents=True, exist_ok=True)
    sources = [
        root / "data/nba_games.csv",
        root / "data/team_box/team_box_2026.rds",
        root / "src/nba_model.py",
    ]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    games = pd.read_csv(sources[0])
    games["game_id"] = games.game_id.astype(str)
    d = next(iter(pyreadr.read_r(str(sources[1])).values()))
    d = d[d.season_type.eq(3) & d.team_home_away.eq("home")].copy()
    post = pd.DataFrame(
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
    games = pd.concat([games, post], ignore_index=True).drop_duplicates("game_id")
    games["date"] = pd.to_datetime(games.date, utc=True)
    games = games.sort_values(["date", "game_id"]).reset_index(drop=True)
    games["home_margin"] = games.home_score - games.away_score
    games["home_win"] = (games.home_margin > 0).astype(int)
    path = out / "pregame_with_2026_playoffs.csv"
    manifest = out / "MANIFEST.json"
    cached = pd.read_csv(path) if path.exists() else None
    old = json.loads(manifest.read_text()) if manifest.exists() else {}
    if cached is not None and old.get("source_files") == hashes and len(cached) == len(games):
        # Upgrade the original feature-only export without recomputing state.
        features = cached.drop(columns=[c for c in games.columns if c in cached], errors="ignore")
    else:
        spec = importlib.util.spec_from_file_location("local_nba_model", sources[2])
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
                "limitations": [
                    "Reconstructed historical forecasts, not original issued predictions",
                    "Do not use outcomes or current-game scores as features",
                ],
            },
            indent=2,
        )
    )
    print("Exported", len(result), "game rows")


if __name__ == "__main__":
    main()
