"""Targeted public catalogs for winner/qualification and majority/control rules."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

SOURCE = "kalshi_implication_catalog_v1"
SERIES = (
    "KXNBA",
    "KXNBAECFQUAL",
    "KXNBAWCFQUAL",
    "KXNBAEAST",
    "KXNBAWEST",
    "KXHOUSE",
    "KXSENATE",
    "HOUSE",
    "SENATE",
    "KXDHOUSESEATS",
    "KXRHOUSESEATS",
    "KXDSENATESEATS",
    "RHOUSESEATS",
    "RSENATESEATS",
)


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.5)
    cached = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): p
        for p, m in store.iter_records(SOURCE)
    }
    markets = {}
    coverage = []
    requested = 0
    for series in SERIES:
        for endpoint in ("/markets", "/historical/markets"):
            cursor = ""
            count = 0
            complete = False
            seen = set()
            for page in range(4):
                params = {"series_ticker": series, "limit": 1000}
                if endpoint == "/markets":
                    params["status"] = "settled"
                if cursor:
                    params["cursor"] = cursor
                url = BASE + endpoint
                key = url, json.dumps(params, sort_keys=True)
                if key not in cached:
                    if requested >= 96 or shutil.disk_usage(".").free < 24 * 1024**3:
                        raise RuntimeError("Bounded catalog cap")
                    response = client.get(url, params=params)
                    store.write_raw(
                        SOURCE,
                        "catalog-" + uuid4().hex,
                        response.content,
                        {"url": url, "params": params, "kind": "markets"},
                    )
                    cached[key] = response.content
                    requested += 1
                doc = json.loads(cached[key])
                if not isinstance(doc.get("markets"), list):
                    raise TypeError("Missing markets")
                for market in doc["markets"]:
                    markets[market["ticker"]] = market
                count += len(doc["markets"])
                cursor = doc.get("cursor")
                if not cursor:
                    complete = True
                    break
                if cursor in seen:
                    raise ValueError("Repeated cursor")
                seen.add(cursor)
            coverage.append(
                {"series_query": series, "endpoint": endpoint, "rows": count, "complete": complete}
            )
            print(series, endpoint, count, complete, flush=True)
    out = Path("reports/kalshi/implication_catalog_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "coverage.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "contracts": len(markets),
                "queries": coverage,
                "new_requests": requested,
            },
            indent=2,
        )
    )
    examples = {}
    for ticker, m in sorted(markets.items()):
        examples.setdefault(ticker.split("-")[0], m)
    (out / "examples.json").write_text(json.dumps(examples, indent=2))
    print("Complete", len(markets), "unique contracts", flush=True)


if __name__ == "__main__":
    main()
