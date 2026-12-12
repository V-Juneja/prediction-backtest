"""Collect every admitted amount bracket at the registered 07:00 entry."""

import hashlib
import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.audit_rain_amount_inputs import OUT, prepare
from scripts.kalshi_evidence_suite import timestamp

SOURCE = "kalshi_rain_amount_candles_v1"


def main():
    markets, days, _, _ = prepare()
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
    requested = expected = 0
    for day in days:
        params = {
            "start_ts": day["decision"],
            "end_ts": day["decision"] + 7200,
            "period_interval": 60,
        }
        for c in day["contracts"]:
            expected += 1
            ticker = c["ticker"]
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key in cache:
                continue
            if requested >= 150 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            r = client.get(url, params=params)
            if not isinstance(r.json().get("candlesticks"), list):
                raise TypeError("Missing candles")
            meta = {
                "url": url,
                "params": params,
                "kind": "candles",
                "ticker": ticker,
                "event": c["event"],
                "target_date": day["target"],
                "selection": "All structurally admitted nonzero-threshold brackets; exact 07:00 entry only",
            }
            store.write_raw(SOURCE, "candles-" + uuid4().hex, r.content, meta)
            cache[key] = r.content, meta
            requested += 1
            if requested % 20 == 0:
                print(requested, ticker, flush=True)
    result = {
        "complete": True,
        "contracts": expected,
        "new_requests": requested,
        "input_audit_sha256": hashlib.sha256((OUT / "input_audit.json").read_bytes()).hexdigest(),
    }
    (OUT / "collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
