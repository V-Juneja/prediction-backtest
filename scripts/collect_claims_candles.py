"""All admitted claims brackets, fixed two-hour window around delayed entry."""

import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_claims_calendar import OUT, SOURCE, catalog, prepare
from scripts.kalshi_evidence_suite import timestamp


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.4)
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): p
        for p, m in store.iter_records(SOURCE)
    }
    url = BASE + "/historical/cutoff"
    key = url, "{}"
    if key not in cache:
        response = client.get(url)
        store.write_raw(
            SOURCE,
            "cutoff-" + uuid4().hex,
            response.content,
            {"url": url, "params": {}, "kind": "cutoff"},
        )
        cache[key] = response.content
    cutoff = timestamp(json.loads(cache[key])["market_settled_ts"])
    markets, _ = catalog()
    events, excluded = prepare(markets)
    requested = 0
    count = 0
    for event in events:
        for ticker, _ in event["tickers"]:
            count += 1
            url = (
                BASE + f"/historical/markets/{ticker}/candlesticks"
                if timestamp(markets[ticker]["settlement_ts"]) < cutoff
                else BASE + f"/series/KXJOBLESSCLAIMS/markets/{ticker}/candlesticks"
            )
            params = {
                "start_ts": event["entry"] - 3600,
                "end_ts": event["entry"] + 3600,
                "period_interval": 60,
            }
            key = url, json.dumps(params, sort_keys=True)
            if key in cache:
                continue
            if requested >= 800 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap")
            response = client.get(url, params=params)
            if not isinstance(response.json().get("candlesticks"), list):
                raise TypeError("Missing candle schema")
            store.write_raw(
                SOURCE,
                "candles-" + uuid4().hex,
                response.content,
                {
                    "url": url,
                    "params": params,
                    "kind": "candles",
                    "ticker": ticker,
                    "event": event["event"],
                },
            )
            requested += 1
            if requested % 20 == 0:
                print(requested, ticker, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "collection.json").write_text(
        json.dumps(
            {
                "complete": True,
                "events": len(events),
                "contracts": count,
                "new_requests": requested,
                "excluded": excluded,
                "selection": "All rule-admitted brackets; exact pre-release fixed entry, no winner selection",
            },
            indent=2,
        )
    )
    print("Complete", count, "contracts", requested, "new requests", flush=True)


if __name__ == "__main__":
    main()
