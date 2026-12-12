"""All admitted games, fixed delayed-entry windows; no forecast-price selection."""

import json
import hashlib
import shutil
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.extract_mlb_weather_inputs import OUT, utc

SOURCE = "kalshi_mlb_weather_candles_v1"


def main():
    audit = json.loads((OUT / "contract_audit.json").read_text())
    store, client = RawStore(), PoliteClient(min_interval=0.4)
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): p for p, m in store.iter_records(SOURCE)}
    requests = 0

    def fetch(url, params, meta):
        nonlocal requests
        key = url, json.dumps(params, sort_keys=True)
        if key not in cache:
            if requests >= 170 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk guard")
            response = client.get(url, params=params)
            response.raise_for_status()
            store.write_raw(SOURCE, "input-" + uuid4().hex, response.content, dict(meta, url=url, params=params))
            cache[key] = response.content
            requests += 1
        return json.loads(cache[key])

    cutoff = utc(fetch(BASE + "/historical/cutoff", {}, {"kind": "cutoff"})["market_settled_ts"])
    for row in audit["admitted"]:
        ticker = row["ticker"]
        route = f"/historical/markets/{ticker}/candlesticks" if utc(row["settlement_ts"]) < cutoff else f"/series/KXMLBGAME/markets/{ticker}/candlesticks"
        params = {"start_ts": int(utc(row["decision"]).timestamp()) + 3600, "end_ts": int(utc(row["start"]).timestamp()) - 1, "period_interval": 60}
        value = fetch(BASE + route, params, {"kind": "candles", "ticker": ticker, "game_pk": row["game_pk"], "selection": "All admitted Chicago home games; decision+1h until before original start"})
        if not isinstance(value.get("candlesticks"), list):
            raise ValueError("Missing candle array")
        if requests and requests % 20 == 0:
            print("new_requests", requests, ticker, flush=True)
    (OUT / "collection.json").write_text(json.dumps({"complete": True, "contracts": len(audit["admitted"]), "new_requests": requests, "contract_audit_sha256": hashlib.sha256((OUT / "contract_audit.json").read_bytes()).hexdigest()}, indent=2) + "\n")
    print("complete", len(audit["admitted"]), requests, flush=True)


if __name__ == "__main__":
    main()
