"""Bounded cached quote collection after definition-only range selection."""

import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_range_replication import OUT, SOURCE, SPEC, quote_parameters, select


def main():
    spec = json.loads(SPEC.read_text())
    relations, markets = select(spec)
    store = RawStore()
    client = PoliteClient(min_interval=0.4)
    cached = {
        (meta["ticker"], json.dumps(meta["params"], sort_keys=True))
        for _, meta in store.iter_records(SOURCE)
        if meta.get("kind") == "candles"
    }
    requested = 0
    for ticker, m in sorted(markets.items()):
        params = quote_parameters(m, spec)
        if (ticker, json.dumps(params, sort_keys=True)) in cached:
            continue
        if requested >= 400 or shutil.disk_usage(".").free < 24 * 1024**3:
            raise RuntimeError("Bounded request/disk cap")
        url = BASE + f"/historical/markets/{ticker}/candlesticks"
        response = client.get(url, params=params)
        if not isinstance(response.json().get("candlesticks"), list):
            raise TypeError("Missing candles")
        store.write_raw(
            SOURCE,
            "candles-" + uuid4().hex,
            response.content,
            {"url": url, "params": params, "kind": "candles", "ticker": ticker},
        )
        requested += 1
        if requested % 20 == 0:
            print(requested, "new requests", flush=True)
    (OUT / "collection.json").write_text(
        json.dumps(
            {
                "complete": True,
                "contracts": len(markets),
                "relations": len(relations),
                "new_requests": requested,
                "selection": "Fixed date/hour/central-strike ladder; not based on eventual value or outcome",
            },
            indent=2,
        )
    )
    print("Complete", len(relations), "relations", len(markets), "contracts", flush=True)


if __name__ == "__main__":
    main()
