"""Resume both immutable NBA game-series traversals, with explicit exhaustion."""

import json
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore


def main():
    store, client = RawStore(), PoliteClient(min_interval=0.4)
    source = "kalshi_nba_injury_catalog_v1"
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): p for p, m in store.iter_records(source)}
    for endpoint in ("/markets", "/historical/markets"):
        cursor = ""
        for _ in range(40):
            params = {"series_ticker": "KXNBAGAME", "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            url = BASE + endpoint
            key = url, json.dumps(params, sort_keys=True)
            if key not in cache:
                if shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Disk guard")
                response = client.get(url, params=params)
                response.raise_for_status()
                store.write_raw(source, "catalog-" + uuid4().hex, response.content, {"url": url, "params": params, "kind": "markets", "selection": "Complete fixed NBA game-series traversal"})
                cache[key] = response.content
            doc = json.loads(cache[key])
            if not isinstance(doc.get("markets"), list):
                raise ValueError("Missing market array")
            cursor = doc.get("cursor")
            if not cursor:
                break
        else:
            raise RuntimeError("Page cap; review before expanding")
    print("Both cached NBA catalog traversals exhausted")


if __name__ == "__main__":
    main()
