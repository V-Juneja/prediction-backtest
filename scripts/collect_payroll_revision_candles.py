"""All definition-admitted combined payroll revision brackets in fixed windows."""

import hashlib
import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.audit_payroll_revision_inputs import OUT, catalog
from scripts.kalshi_evidence_suite import timestamp

SOURCE = "kalshi_payroll_revision_candles_v1"


def main():
    audit = json.loads((OUT / "input_audit.json").read_text())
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
    requested = expected = 0
    for event in audit["events"]:
        params = {
            "start_ts": event["decision"] + 3600,
            "end_ts": event["decision"] + 6 * 3600,
            "period_interval": 60,
        }
        for c in event["contracts"]:
            expected += 1
            ticker = c["ticker"]
            if timestamp(markets[ticker]["settlement_ts"]) < cutoff:
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
            else:
                url = BASE + f"/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks"
            key = url, json.dumps(params, sort_keys=True)
            if key in cache:
                continue
            if requested >= 100 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            r = client.get(url, params=params)
            if not isinstance(r.json().get("candlesticks"), list):
                raise TypeError("Missing payroll revision candle list")
            meta = {
                "url": url,
                "params": params,
                "kind": "candles",
                "ticker": ticker,
                "event": c["event"],
                "target": event["target"],
                "selection": "All source/rule-admitted brackets, fixed calendar window",
            }
            store.write_raw(SOURCE, "candles-" + uuid4().hex, r.content, meta)
            cache[key] = r.content, meta
            requested += 1
            if requested % 40 == 0:
                print(requested, ticker, flush=True)
    result = {
        "complete": True,
        "events": len(audit["events"]),
        "contracts": expected,
        "new_requests": requested,
        "input_audit_sha256": hashlib.sha256((OUT / "input_audit.json").read_bytes()).hexdigest(),
    }
    (OUT / "collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
