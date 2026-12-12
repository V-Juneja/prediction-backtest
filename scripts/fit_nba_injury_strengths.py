"""Fixed prior-season player ridge strengths; current realized lineups excluded."""

import hashlib
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix
from sklearn.linear_model import Ridge

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT


def main():
    spec = json.loads(Path("experiments/specs/nba_injury_v1.json").read_text())["prior_player_strength"]
    records = list(RawStore().iter_records("local_nba_injury_inputs_v1"))
    raw = [(p, m) for p, m in records if m["kind"] == "local_nba_stints"]
    schedules = [(p, m) for p, m in records if m.get("filename") == "data/nba_games.csv"]
    if len(raw) != 1 or len(schedules) != 1:
        raise ValueError("One frozen stint and game source required")
    stints = pd.read_csv(io.BytesIO(raw[0][0]), dtype={"game_id": str})
    games = pd.read_csv(io.BytesIO(schedules[0][0]), dtype={"game_id": str})
    stints = stints[stints.season.isin(spec["training_seasons"]) & (stints.seconds >= spec["minimum_stint_seconds"])].copy()
    stints = stints.merge(games[["game_id", "date", "season"]], on=["game_id", "season"], validate="many_to_one")
    dates = pd.to_datetime(stints.date, utc=True, format="mixed")
    if len(stints) < 10000 or dates.max() >= pd.Timestamp("2026-01-01T00:00:00Z"):
        raise ValueError("Insufficient or nonpast strength history")
    pairs = [(h.split(","), a.split(",")) for h, a in zip(stints.home_lineup, stints.away_lineup)]
    if any(len(set(h)) != 5 or len(set(a)) != 5 or set(h) & set(a) for h, a in pairs):
        raise ValueError("Invalid older five-player lineup membership")
    players = sorted({p for h, a in pairs for p in h + a})
    index = {p: n for n, p in enumerate(players)}
    ri, ci, values = [], [], []
    for n, (home, away) in enumerate(pairs):
        for player in home:
            ri.append(n); ci.append(index[player]); values.append(1)
        for player in away:
            ri.append(n); ci.append(index[player]); values.append(-1)
    x = csr_matrix((values, (ri, ci)), shape=(len(pairs), len(players)), dtype=float)
    minutes = stints.seconds.to_numpy() / 60
    y = 48 * stints.margin.to_numpy() / minutes
    if not np.isfinite(y).all():
        raise ValueError("Nonfinite strength labels")
    model = Ridge(alpha=spec["ridge_alpha"], fit_intercept=True, solver="lsqr", tol=1e-8, max_iter=10000).fit(x, y, sample_weight=minutes)
    residual = minutes * (x @ model.coef_ + model.intercept_ - y)
    gradient = x.T @ residual + spec["ridge_alpha"] * model.coef_
    if abs(gradient).max() > 0.1 or abs(residual.sum()) > 0.001:
        raise ValueError("Independent ridge normal-equation check failed")
    output = {"coef": dict(zip(players, model.coef_.tolist())), "intercept": float(model.intercept_), "training_stints": len(stints), "training_games": stints.game_id.nunique(), "training_game_ids": sorted(stints.game_id.unique()), "latest_training_game_date": dates.max().isoformat(), "raw_stints_sha256": raw[0][1]["sha256"], "raw_games_sha256": schedules[0][1]["sha256"], "training_game_ids_sha256": hashlib.sha256(json.dumps(sorted(stints.game_id.unique())).encode()).hexdigest(), "max_normal_equation_residual": float(abs(gradient).max()), "scope": "Prior-season strengths only; no current-game realized starter or stint features"}
    (OUT / "player_strengths.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({k: v for k, v in output.items() if k not in ("coef", "training_game_ids")}))


if __name__ == "__main__":
    main()
