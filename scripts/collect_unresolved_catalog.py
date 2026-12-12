"""Bounded follow-up catalog for unresolved PPI, retail, snow and wind tests."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

SOURCE = "kalshi_unresolved_catalog_v1"
SERIES = (
    "KXUSPPI",
    "KXUSPPIYOY",
    "KXUSRETAIL",
    "RETAIL",
    "KXSNOWNYC",
    "KXSNOWNY",
    "KXSNOWNYM",
    "SNOWNY",
    "SNOWNYM",
    "KXWINDSPEEDNYC",
    "KXWINDSPEEDBOS",
    "KXWINDSPEEDCHI",
    "KXWINDSPEEDSFO",
)


def main():
    store = RawStore()
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): p
        for p, m in store.iter_records(SOURCE)
    }
    client = PoliteClient(min_interval=0.4)
    markets = {}
    coverage = []
    requested = 0
    for series in SERIES:
        for endpoint in ("/markets", "/historical/markets"):
            cursor = ""
            complete = False
            count = 0
            for page in range(12):
                params = {"series_ticker": series, "limit": 1000}
                if endpoint == "/markets":
                    params["status"] = "settled"
                if cursor:
                    params["cursor"] = cursor
                url = BASE + endpoint
                key = url, json.dumps(params, sort_keys=True)
                if key not in cache:
                    if requested >= 160 or shutil.disk_usage(".").free < 24 * 1024**3:
                        raise RuntimeError("Collection safety cap")
                    response = client.get(url, params=params)
                    store.write_raw(
                        SOURCE,
                        "catalog-" + uuid4().hex,
                        response.content,
                        {"url": url, "params": params, "kind": "markets"},
                    )
                    cache[key] = response.content
                    requested += 1
                doc = json.loads(cache[key])
                if not isinstance(doc.get("markets"), list):
                    raise TypeError("Invalid catalog schema")
                for market in doc["markets"]:
                    markets[market["ticker"]] = market
                count += len(doc["markets"])
                cursor = doc.get("cursor")
                if not cursor:
                    complete = True
                    break
            coverage.append(
                {"series_query": series, "endpoint": endpoint, "rows": count, "complete": complete}
            )
            print(series, endpoint, count, complete, flush=True)
    out = Path("reports/kalshi/unresolved_catalog_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "new_requests": requested,
                "unique_markets": len(markets),
                "queries": coverage,
            },
            indent=2,
        )
    )
    for series in sorted({ticker.split("-")[0] for ticker in markets}):
        selected = [m for t, m in markets.items() if t.startswith(series + "-")]
        events = {m["event_ticker"] for m in selected}
        print(series, len(selected), "contracts", len(events), "events", flush=True)
    examples = {
        series: next(m for t, m in markets.items() if t.startswith(series + "-"))
        for series in sorted({t.split("-")[0] for t in markets})
    }
    (out / "examples.json").write_text(json.dumps(examples, indent=2))


if __name__ == "__main__":
    main()
