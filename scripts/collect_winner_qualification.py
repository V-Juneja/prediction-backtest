"""Fixed shared-lifetime hourly quotes for all admitted NBA title pairs."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_winner_qualification import OUT, SOURCE, SPEC, catalog, prepare


def main():
    spec = json.loads(SPEC.read_text())
    markets, _ = catalog()
    events = json.loads(
        Path("reports/kalshi/implication_catalog_v1/event_definitions.json").read_text()
    )
    relations, excluded = prepare(markets, events)
    store = RawStore()
    client = PoliteClient(min_interval=0.4)
    cached = {
        (m.get("ticker"), json.dumps(m["params"], sort_keys=True))
        for _, m in store.iter_records(SOURCE)
        if m.get("kind") == "candles"
    }
    windows = {}
    for relation in relations:
        for ticker in (relation["winner"], relation["qualifier"]):
            interval = relation["opened"], relation["closed"] - 1
            if ticker in windows and windows[ticker] != interval:
                raise ValueError("Multiple pair windows per contract require explicit union")
            windows[ticker] = interval
    requested = 0
    expected = 0
    for ticker, (start, end) in sorted(windows.items()):
        while start < end:
            stop = min(end, start + 2000 * 3600)
            params = {"start_ts": start, "end_ts": stop, "period_interval": 60}
            key = ticker, json.dumps(params, sort_keys=True)
            expected += 1
            if key not in cached:
                if requested >= 500 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap; rerun to resume")
                url = BASE + f"/historical/markets/{ticker}/candlesticks"
                response = client.get(url, params=params)
                if not isinstance(response.json().get("candlesticks"), list):
                    raise TypeError("Missing candles")
                store.write_raw(
                    SOURCE,
                    "candles-" + uuid4().hex,
                    response.content,
                    {"url": url, "params": params, "ticker": ticker, "kind": "candles"},
                )
                requested += 1
                if requested % 20 == 0:
                    print(requested, "new requests", flush=True)
            start = stop + 1
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "collection.json").write_text(
        json.dumps(
            {
                "complete": True,
                "relations": len(relations),
                "contracts": len(windows),
                "expected_chunks": expected,
                "new_requests": requested,
                "excluded": excluded,
                "spec": spec,
            },
            indent=2,
        )
    )
    print(
        "Complete",
        len(relations),
        "pairs",
        len(windows),
        "contracts",
        expected,
        "chunks",
        flush=True,
    )


if __name__ == "__main__":
    main()
