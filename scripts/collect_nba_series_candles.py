"""Bounded hourly prices for all registered NBA series decision windows."""

import hashlib
import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_nba_series_inputs import OUT, prepare

SOURCE = "kalshi_nba_series_candles_v1"


def main():
    store = RawStore()
    events, markets, rejected = prepare()
    client = PoliteClient(min_interval=0.4)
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
    for event in events:
        params = {
            "start_ts": min(s["decision"] for s in event["decisions"]) + 3600,
            "end_ts": max(s["decision"] for s in event["decisions"]) + 86400,
            "period_interval": 60,
        }
        if params["end_ts"] - params["start_ts"] > 2000 * 3600:
            raise ValueError("Review expanded candle window")
        for contract in event["contracts"]:
            ticker = contract["ticker"]
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if requests >= 320 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap; rerun to resume")
                r = client.get(url, params=params)
                if not isinstance(r.json().get("candlesticks"), list):
                    raise TypeError("Missing candles")
                meta = {
                    "url": url,
                    "params": params,
                    "kind": "candles",
                    "ticker": ticker,
                    "event": event["event"],
                    "selection": "All registered contracts, fixed decision span",
                }
                store.write_raw(SOURCE, "candles-" + uuid4().hex, r.content, meta)
                cache[key] = r.content, meta
                requests += 1
                if requests % 25 == 0:
                    print(requests, ticker, flush=True)
    data = {
        "complete": True,
        "series": len(events),
        "contracts": sum(len(e["contracts"]) for e in events),
        "decisions": sum(len(e["decisions"]) for e in events),
        "new_requests": requests,
        "rejected": rejected,
        "decision_inputs_sha256": hashlib.sha256(
            (OUT / "decision_inputs.json").read_bytes()
        ).hexdigest(),
    }
    (OUT / "collection.json").write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data), flush=True)


if __name__ == "__main__":
    main()
