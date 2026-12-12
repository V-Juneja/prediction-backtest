"""Bounded NBA regular-season quote sample matched to existing local features."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

import pandas as pd

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore


def main():
    if shutil.disk_usage(".").free < 20 * 1024**3:
        raise RuntimeError("Less than 20 GiB free")
    store = RawStore()
    client = PoliteClient(min_interval=0.25)
    source = "kalshi_sports_extension"
    cache = {}
    markets = {}
    for payload, meta in store.iter_records(source):
        d = json.loads(payload)
        if meta["url"].endswith("/historical/markets"):
            markets.update({m["ticker"]: m for m in d["markets"]})
        elif "/candlesticks" in meta["url"]:
            cache[meta["ticker"]] = True
    if not markets:
        url = BASE + "/historical/markets"
        params = {"series_ticker": "KXNBAGAME", "limit": 1000}
        r = client.get(url, params=params)
        d = r.json()
        if not isinstance(d.get("markets"), list):
            raise ValueError("Missing markets")
        store.write_raw(source, f"markets-{uuid4().hex}", r.content, {"url": url, "params": params})
        markets = {m["ticker"]: m for m in d["markets"]}
    games = pd.read_csv("/Users/vj/sports-analysis/data/nba_games.csv")
    games["tipoff"] = pd.to_datetime(games.date, utc=True)
    games["local_date"] = (
        games.tipoff.dt.tz_convert("America/New_York").dt.strftime("%y%b%d").str.upper()
    )
    alias = {
        "NYK": "NY",
        "SAS": "SA",
        "GSW": "GS",
        "NOP": "NO",
        "UTA": "UTAH",
        "WAS": "WSH",
        "BKN": "BKN",
    }
    reverse = {v: k for k, v in alias.items()}
    lookup = {
        r.local_date
        + reverse.get(r.away_team, r.away_team)
        + reverse.get(r.home_team, r.home_team): int(r.tipoff.timestamp())
        for r in games.itertuples()
    }
    # Match explicit date and both team codes, independently of scores or winners.
    by_event = {}
    for t, m in sorted(markets.items()):
        event = m.get("event_ticker", "")
        suffix = event.removeprefix("KXNBAGAME-")
        if suffix in lookup:
            by_event.setdefault(event, (t, m, lookup[suffix]))
    chosen = sorted(by_event.items(), key=lambda x: x[1][2])[-100:]
    for i, (event, (ticker, m, tipoff)) in enumerate(chosen, 1):
        if ticker not in cache:
            url = BASE + f"/historical/markets/{ticker}/candlesticks"
            params = {"start_ts": tipoff - 86400, "end_ts": tipoff - 3600, "period_interval": 60}
            r = client.get(url, params=params)
            d = r.json()
            if not isinstance(d.get("candlesticks"), list):
                raise ValueError("Missing candles")
            store.write_raw(
                source,
                f"candles-{uuid4().hex}",
                r.content,
                {"url": url, "params": params, "ticker": ticker, "event": event, "tipoff": tipoff},
            )
        print(f"{i}/{len(chosen)} {ticker}", flush=True)
    out = Path("reports/kalshi/nba_model_replay_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "collection.json").write_text(
        json.dumps(
            {
                "catalog_contracts": len(markets),
                "matched_regular_season_events": len(by_event),
                "chosen": len(chosen),
                "scope": "Latest 100 matched regular-season events in first 1000 historical series contracts; deliberately bounded, not full coverage",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
