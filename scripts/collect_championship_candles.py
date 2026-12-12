"""Bounded public title prices for all registered delayed decision windows."""

import hashlib
import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.audit_championship_inputs import OUT
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_winner_qualification import catalog

SOURCE = "kalshi_championship_candles_v1"


def main():
    inputs = json.loads((OUT / "decision_inputs.json").read_text())
    markets, _ = catalog()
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
    requested = 0
    for event in inputs["events"]:
        params = {
            "start_ts": min(s["decision"] for s in event["decisions"]) + 3600,
            "end_ts": max(s["decision"] for s in event["decisions"]) + 86400,
            "period_interval": 60,
        }
        if params["end_ts"] - params["start_ts"] > 2000 * 3600:
            raise ValueError("Review expanded title collection window")
        for contract in event["contracts"]:
            ticker = contract["ticker"]
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if requested >= 40 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap")
                r = client.get(url, params=params)
                if not isinstance(r.json().get("candlesticks"), list):
                    raise TypeError("Missing candles")
                meta = {
                    "url": url,
                    "params": params,
                    "kind": "candles",
                    "ticker": ticker,
                    "event": event["event"],
                    "selection": "All registered playoff title contracts, fixed decision span",
                }
                store.write_raw(SOURCE, "candles-" + uuid4().hex, r.content, meta)
                cache[key] = r.content, meta
                requested += 1
                if requested % 8 == 0:
                    print(requested, ticker, flush=True)
    result = {
        "complete": True,
        "contracts": sum(len(e["contracts"]) for e in inputs["events"]),
        "new_requests": requested,
        "decision_inputs_sha256": hashlib.sha256(
            (OUT / "decision_inputs.json").read_bytes()
        ).hexdigest(),
    }
    (OUT / "collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
