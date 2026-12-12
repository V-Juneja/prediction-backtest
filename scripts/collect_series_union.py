"""Collect complete shared lifetimes for the exact-score union diagnostic."""

import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_series_union import OUT, SOURCE, catalog, prepare


def main():
    markets = catalog()
    relations = prepare(markets)
    store, client = RawStore(), PoliteClient(min_interval=0.4)
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): (p, m)
        for p, m in store.iter_records(SOURCE)
    }
    url = BASE + "/historical/cutoff"
    if (url, "{}") not in cache:
        r = client.get(url)
        meta = {"url": url, "params": {}, "kind": "cutoff"}
        store.write_raw(SOURCE, "cutoff-" + uuid4().hex, r.content, meta)
        cache[(url, "{}")] = r.content, meta
    cutoff = timestamp(json.loads(cache[(url, "{}")][0])["market_settled_ts"])
    requests = 0
    for relation in relations:
        params = {
            "start_ts": relation["opened"],
            "end_ts": relation["closed"] - 1,
            "period_interval": 60,
        }
        if params["end_ts"] - params["start_ts"] > 2000 * 3600:
            raise ValueError("Shared lifetime needs explicit chunks")
        for ticker in relation["tickers"]:
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if requests >= 160 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap; rerun to resume")
                r = client.get(url, params=params)
                if not isinstance(r.json().get("candlesticks"), list):
                    raise TypeError("Missing candle list")
                meta = {
                    "url": url,
                    "params": params,
                    "ticker": ticker,
                    "kind": "candles",
                    "relation": relation["id"],
                    "event": relation["event"],
                }
                store.write_raw(SOURCE, "candles-" + uuid4().hex, r.content, meta)
                cache[key] = r.content, meta
                requests += 1
                if requests % 20 == 0:
                    print(requests, ticker, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "complete": True,
        "relations": len(relations),
        "new_requests": requests,
        "selection": "All structurally matched relations, whole shared lifetime; no price/outcome selection",
    }
    (OUT / "collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
