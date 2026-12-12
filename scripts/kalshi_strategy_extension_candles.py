"""Bounded resumable full-lifetime hourly candles for selected strategy inputs."""

import json
import shutil
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore


def main():
    store = RawStore()
    source = "kalshi_strategy_extension"
    markets = {}
    cached = set()
    requested = 0
    for payload, meta in store.iter_records(source):
        d = json.loads(payload)
        if meta["url"].endswith("/historical/markets"):
            for m in d["markets"]:
                markets[m["ticker"]] = m
        elif "/candlesticks" in meta["url"]:
            cached.add((meta["url"], json.dumps(meta["params"], sort_keys=True)))
    client = PoliteClient(min_interval=0.3)
    counts = {}
    for t, m in sorted(markets.items()):
        if m.get("result") not in ("yes", "no"):
            continue
        start = int(datetime.fromisoformat(m["open_time"]).timestamp())
        end = int(datetime.fromisoformat(m["close_time"]).timestamp())
        parts = 0
        for left in range(start, end, 4096 * 3600):
            url = BASE + f"/historical/markets/{t}/candlesticks"
            params = {
                "start_ts": left,
                "end_ts": min(end, left + 4096 * 3600),
                "period_interval": 60,
            }
            key = (url, json.dumps(params, sort_keys=True))
            if key not in cached:
                if requested >= 64:
                    raise RuntimeError("64-request run cap reached; rerun to resume")
                if shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Less than 24 GiB free")
                r = client.get(url, params=params)
                d = r.json()
                if not isinstance(d.get("candlesticks"), list):
                    raise TypeError("Missing candlesticks")
                store.write_raw(
                    source,
                    f"candles-{uuid4().hex}",
                    r.content,
                    {"url": url, "params": params, "ticker": t},
                )
                cached.add(key)
                requested += 1
            parts += 1
        counts[t] = parts
        print(t, parts, flush=True)
    out = Path("reports/kalshi/deadline_replay_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "collection.json").write_text(
        json.dumps(
            {
                "markets": len(counts),
                "new_requests": requested,
                "chunks_by_market": counts,
                "scope": "Selected Fed series; bounded read-only full-lifetime hourly chunks, not full universe",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
