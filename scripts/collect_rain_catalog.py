"""Bounded current/historical daily rain catalog, preserving every returned city."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

SOURCE = "kalshi_rain_catalog_v1"


def main():
    store = RawStore()
    client = PoliteClient(min_interval=0.4)
    cache = {
        (m["url"], json.dumps(m["params"], sort_keys=True)): p
        for p, m in store.iter_records(SOURCE)
    }
    markets = {}
    coverage = []
    requested = 0
    for endpoint in ("/markets", "/historical/markets"):
        cursor = ""
        seen = set()
        count = 0
        complete = False
        for page in range(12):
            params = {"series_ticker": "KXRAIN", "limit": 1000}
            if endpoint == "/markets":
                params["status"] = "settled"
            if cursor:
                params["cursor"] = cursor
            url = BASE + endpoint
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if requested >= 24 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded metadata cap")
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
                raise TypeError("Missing markets")
            for m in doc["markets"]:
                markets[m["ticker"]] = m
            count += len(doc["markets"])
            cursor = doc.get("cursor")
            print(endpoint, page, len(doc["markets"]), flush=True)
            if not cursor:
                complete = True
                break
            if cursor in seen:
                raise ValueError("Repeated pagination cursor")
            seen.add(cursor)
        coverage.append({"endpoint": endpoint, "rows": count, "complete": complete})
    out = Path("reports/kalshi/rain_occurrence_v1")
    out.mkdir(parents=True, exist_ok=True)
    selected = [m for t, m in markets.items() if t.endswith("-NYC")]
    (out / "catalog_coverage.json").write_text(
        json.dumps(
            {
                "source": SOURCE,
                "queries": coverage,
                "contracts": len(markets),
                "nyc_contracts": len(selected),
                "new_requests": requested,
            },
            indent=2,
        )
    )
    if selected:
        print(
            "NYC examples",
            json.dumps(
                [
                    {
                        k: m.get(k)
                        for k in (
                            "ticker",
                            "rules_primary",
                            "expiration_value",
                            "result",
                            "open_time",
                            "close_time",
                            "settlement_ts",
                        )
                    }
                    for m in (selected[0], selected[-1])
                ]
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
