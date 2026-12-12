"""Export point labels from the already preserved original local RDS snapshots."""

import hashlib
import io
import json
import tempfile
from pathlib import Path

import pandas as pd
import pyreadr

from pp.data.store import RawStore
from scripts.nba_injury_player_inputs import boxes

SOURCE = "local_nba_prop_stats_v1"
OUT = Path("reports/kalshi/nba_props_v1")


def main():
    store = RawStore()
    cache = {m["original_rds_sha256"] for _, m in store.iter_records(SOURCE)}
    for payload, meta in store.iter_records("local_nba_injury_inputs_v1"):
        if meta["kind"] != "local_player_box_rds" or meta["sha256"] in cache:
            continue
        with tempfile.NamedTemporaryFile(suffix=".rds") as f:
            f.write(payload); f.flush()
            frame = next(iter(pyreadr.read_r(f.name).values()))
        exported = frame[["game_id", "athlete_id", "points"]].to_csv(index=False).encode()
        store.write_raw(SOURCE, "points-" + meta["sha256"][:16], exported, {"url": meta["url"], "params": {}, "kind": "local_point_csv_export", "original_rds_sha256": meta["sha256"], "decoder": "pyreadr " + pyreadr.__version__, "selection": "All original player rows; no target player, outcome or price filter"})
    frame, hashes = boxes()
    prior = frame[frame.season == 2025]
    unknown = set(prior[prior.minutes.isna()].athlete_id)
    totals = prior[~prior.athlete_id.isin(unknown)].groupby("athlete_id").agg(minutes=("minutes", "sum"), name=("athlete_display_name", "last")).reset_index().sort_values(["minutes", "athlete_id"], ascending=[False, True]).head(10)
    chosen = totals.to_dict(orient="records")
    spec = json.loads(Path("experiments/specs/nba_props_v1.json").read_text())
    if [r["athlete_id"] for r in chosen] != spec["selected_player_ids"]:
        raise ValueError("Prior-minute player cohort differs from frozen selection")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "player_selection.json").write_text(json.dumps({"players": chosen, "source_sha256": hashes, "spec_sha256": hashlib.sha256(Path("experiments/specs/nba_props_v1.json").read_bytes()).hexdigest(), "scope": "Complete-minute prior-season selection, before entry-price collection"}, indent=2) + "\n")
    print(json.dumps({"selected_players": len(chosen), "names": [r["name"] for r in chosen]}))


if __name__ == "__main__":
    main()
