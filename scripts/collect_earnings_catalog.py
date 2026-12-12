"""Resume only the immutable 182-series earnings discovery cohort."""

import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

SOURCE = "kalshi_earnings_discovery_v1"


def main():
    store, client = RawStore(), PoliteClient(min_interval=0.4)
    records = list(store.iter_records(SOURCE))
    selected = [json.loads(p) for p, m in records if m.get("kind") == "selected_series"]
    if len(selected) != 1 or len(selected[0]) != 182:
        raise ValueError("One frozen 182-series selection required")
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): p for p, m in records if m.get("kind") == "markets"}
    requests = 0
    for series in selected[0]:
        for endpoint in ("/markets", "/historical/markets"):
            cursor = ""
            for _ in range(5):
                params = {"series_ticker": series["ticker"], "limit": 1000}
                if cursor:
                    params["cursor"] = cursor
                url = BASE + endpoint
                key = url, json.dumps(params, sort_keys=True)
                if key not in cache:
                    if requests >= 400 or shutil.disk_usage(".").free < 24 * 1024**3:
                        raise RuntimeError("Bounded collection guard")
                    response = client.get(url, params=params)
                    response.raise_for_status()
                    store.write_raw(SOURCE, "catalog-" + uuid4().hex, response.content, {"url": url, "params": params, "kind": "markets", "selection": "Immutable 182-series cohort"})
                    cache[key] = response.content
                    requests += 1
                doc = json.loads(cache[key])
                if not isinstance(doc.get("markets"), list):
                    raise ValueError("Missing market array")
                cursor = doc.get("cursor")
                if not cursor:
                    break
            else:
                raise RuntimeError("Pagination cap; review before extending")
    print("complete new_requests", requests)


if __name__ == "__main__":
    main()
