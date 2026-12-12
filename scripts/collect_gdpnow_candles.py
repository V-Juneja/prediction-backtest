"""Collect all admitted GDP brackets at a fixed calendar window."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_gdpnow_replay import CANDLES, OUT, catalog, prepare


def main():
    store = RawStore()
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): (p, m)
        for p, m in store.iter_records(CANDLES)
    }
    client = PoliteClient(min_interval=0.4)
    url = BASE + "/historical/cutoff"
    key = url, "{}"
    if key not in cache:
        response = client.get(url)
        store.write_raw(
            CANDLES,
            "cutoff-" + uuid4().hex,
            response.content,
            {"url": url, "params": {}, "kind": "cutoff"},
        )
        cache[key] = response.content, {"kind": "cutoff"}
    cutoff = timestamp(json.loads(cache[key][0])["market_settled_ts"])
    markets, _ = catalog()
    data = json.loads(Path("data/derived/gdpnow_v1/workbook.json").read_text())
    events = prepare(markets, data)
    requested = 0
    expected = 0
    for event in events:
        for ticker, _ in event["tickers"]:
            expected += 1
            params = {
                "start_ts": event["decision"] + 3600,
                "end_ts": event["decision"] + 7 * 86400,
                "period_interval": 60,
            }
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if requested >= 800 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap; rerun to resume")
                response = client.get(url, params=params)
                doc = response.json()
                if not isinstance(doc.get("candlesticks"), list):
                    raise TypeError("Missing candles")
                meta = {
                    "url": url,
                    "params": params,
                    "kind": "candles",
                    "ticker": ticker,
                    "event": event["event"],
                    "selection": "All rule-admitted brackets; fixed first-of-following-quarter window",
                }
                store.write_raw(CANDLES, "candles-" + uuid4().hex, response.content, meta)
                cache[key] = response.content, meta
                requested += 1
                if requested % 20 == 0:
                    print(requested, ticker, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "collection.json").write_text(
        json.dumps(
            {
                "complete": True,
                "events": len(events),
                "contracts": expected,
                "new_requests": requested,
                "selection": "All admitted brackets in fixed calendar window; no winner selection",
            },
            indent=2,
        )
    )
    print(
        "Complete",
        len(events),
        "events",
        expected,
        "contracts",
        requested,
        "new requests",
        flush=True,
    )


if __name__ == "__main__":
    main()
