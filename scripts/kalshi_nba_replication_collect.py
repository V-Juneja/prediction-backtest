"""Bounded, cached 2025 playoff market/quote collection for NBA replication."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pandas as pd

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_nba_model_replay import ALIASES


def main():
    store = RawStore()
    source = "kalshi_nba_replication"
    pages = {}
    quote_cache = set()
    hashes = set()
    for name in ("kalshi_sports_extension", source):
        for payload, meta in store.iter_records(name):
            doc = json.loads(payload)
            if (
                meta["url"].endswith("/historical/markets")
                and meta["params"].get("series_ticker") == "KXNBAGAME"
            ):
                pages[meta["params"].get("cursor", "")] = doc
                hashes.add(meta["sha256"])
            elif name == source and "/candlesticks" in meta["url"]:
                quote_cache.add(meta["ticker"])
    client = PoliteClient(min_interval=0.3)
    cursor = ""
    markets = {}
    fetched = 0
    for page in range(4):
        if cursor not in pages:
            params = {"series_ticker": "KXNBAGAME", "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            url = BASE + "/historical/markets"
            r = client.get(url, params=params)
            doc = r.json()
            if not isinstance(doc.get("markets"), list):
                raise TypeError("Missing market array")
            store.write_raw(
                source, "markets-" + uuid4().hex, r.content, {"url": url, "params": params}
            )
            pages[cursor] = doc
        doc = pages[cursor]
        markets.update({m["ticker"]: m for m in doc["markets"]})
        cursor = doc.get("cursor") or ""
        print("Catalog page", page + 1, "contracts", len(markets), flush=True)
        if not cursor:
            break
    games = pd.read_csv("data/derived/nba_research_v2/playoff_schedule.csv")
    games = games[games.season.eq(2025)]
    games["date"] = pd.to_datetime(games.date, utc=True)
    reverse = {v: k for k, v in ALIASES.items()}
    lookup = {
        r.date.tz_convert("America/New_York").strftime("%y%b%d").upper()
        + reverse.get(r.away_team, r.away_team)
        + reverse.get(r.home_team, r.home_team): int(r.date.timestamp())
        for r in games.itertuples()
    }
    chosen = {}
    for t, m in sorted(markets.items()):
        event = m.get("event_ticker", "")
        suffix = event.removeprefix("KXNBAGAME-")
        if suffix in lookup:
            chosen.setdefault(event, (t, lookup[suffix]))
    for i, (event, (ticker, tipoff)) in enumerate(sorted(chosen.items()), 1):
        if ticker not in quote_cache:
            if fetched >= 120:
                raise RuntimeError("120-request quote cap; rerun to resume")
            if shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Less than 24 GiB free")
            url = BASE + f"/historical/markets/{ticker}/candlesticks"
            params = {"start_ts": tipoff - 86400, "end_ts": tipoff - 3600, "period_interval": 60}
            r = client.get(url, params=params)
            doc = r.json()
            if not isinstance(doc.get("candlesticks"), list):
                raise TypeError("Missing candle array")
            store.write_raw(
                source,
                "candles-" + uuid4().hex,
                r.content,
                {"url": url, "params": params, "ticker": ticker, "event": event, "tipoff": tipoff},
            )
            fetched += 1
        print(f"{i}/{len(chosen)} {ticker}", flush=True)
    out = Path("reports/kalshi/nba_replication_v2")
    out.mkdir(parents=True, exist_ok=True)
    (out / "collection.json").write_text(
        json.dumps(
            {
                "catalog_contracts": len(markets),
                "matched_2025_playoff_events": len(chosen),
                "schedule_events": len(lookup),
                "new_quote_requests": fetched,
                "scope": "Earlier-season exploratory replication; four series pages, no result-based event selection",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
