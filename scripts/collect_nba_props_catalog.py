"""All January game events, independent of listed player outcomes or prices."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.nba_injury_player_inputs import boxes, game_table

SOURCE = "kalshi_nba_props_catalog_v1"


def main():
    spec = json.loads(Path("experiments/specs/nba_props_v1.json").read_text())
    frame, _ = boxes()
    games = sorted((g for g in game_table(frame) if spec["evaluation_start"] <= g["game_date"] <= spec["evaluation_end"]), key=lambda r: (r["start"], r["game_id"]))
    store, client = RawStore(), PoliteClient(min_interval=0.4)
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): p for p, m in store.iter_records(SOURCE)}
    prior = {(m["url"], json.dumps(m["params"], sort_keys=True)): (p, m) for p, m in store.iter_records("kalshi_nba_props_discovery_v1")}
    requests = rows = 0
    for i, game in enumerate(games):
        event = "KXNBAPTS-26JAN" + game["game_date"][-2:] + game["away"] + game["home"]
        for endpoint in ("/markets", "/historical/markets"):
            params = {"event_ticker": event, "limit": 1000}
            url = BASE + endpoint
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                meta = {"url": url, "params": params, "kind": "markets", "game_id": game["game_id"], "selection": "All January 2026 source games; fixed event naming, no outcome or price selection"}
                if key in prior:
                    payload, provenance = prior[key]
                    meta["reused_source_sha256"] = provenance["sha256"]
                else:
                    if requests >= 500 or shutil.disk_usage(".").free < 24 * 1024**3:
                        raise RuntimeError("Bounded request/disk guard")
                    response = client.get(url, params=params)
                    response.raise_for_status()
                    payload = response.content
                    requests += 1
                store.write_raw(SOURCE, "catalog-" + uuid4().hex, payload, meta)
                cache[key] = payload
            doc = json.loads(cache[key])
            if not isinstance(doc.get("markets"), list) or doc.get("cursor"):
                raise ValueError("Review missing array or unexpected event pagination")
            rows += len(doc["markets"])
        if (i + 1) % 25 == 0:
            print("games", i + 1, "new_requests", requests, "market_rows", rows, flush=True)
    print("complete games", len(games), "new_requests", requests, "market_rows", rows, flush=True)


if __name__ == "__main__":
    main()
