"""Expand low-temperature coverage to every listed bracket at the fixed entry.

No outcome selection. Existing full-lifetime bracket samples remain unchanged;
new responses cover only the two-hour window around 07:00 New York time.
"""

import json
import shutil
from datetime import datetime, time
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from pp.data.http import PoliteClient
from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp


def main():
    store = RawStore()
    markets = {}
    cached = set()
    targets = {m["target_date"] for _, m in store.iter_records("iem")}
    source = "kalshi_low_nyc_all_brackets"
    for name in ("kalshi_low_nyc", source):
        for payload, meta in store.iter_records(name):
            if meta["url"].endswith("/historical/markets"):
                markets.update({m["ticker"]: m for m in json.loads(payload)["markets"]})
            elif "/candlesticks" in meta["url"]:
                cached.add(meta["ticker"])
    client = PoliteClient(min_interval=0.3)
    selected = []
    requested = 0
    for t, m in sorted(markets.items()):
        try:
            target = datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d").date()
        except (ValueError, IndexError, KeyError):
            continue
        if target.isoformat() not in targets:
            continue
        entry = int(
            datetime.combine(target, time(7), tzinfo=ZoneInfo("America/New_York")).timestamp()
        )
        if not timestamp(m["open_time"]) < entry < timestamp(m["close_time"]):
            continue
        selected.append(t)
        if t not in cached:
            if requested >= 1000:
                raise RuntimeError("1000-request cap; rerun to resume")
            if shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Less than 24 GiB free")
            params = {"start_ts": entry - 3600, "end_ts": entry + 3600, "period_interval": 60}
            url = BASE + f"/historical/markets/{t}/candlesticks"
            response = client.get(url, params=params)
            doc = response.json()
            if not isinstance(doc.get("candlesticks"), list):
                raise TypeError("Missing candles")
            store.write_raw(
                source,
                "candles-" + uuid4().hex,
                response.content,
                {
                    "url": url,
                    "params": params,
                    "ticker": t,
                    "event": m["event_ticker"],
                    "entry": entry,
                },
            )
            requested += 1
        if len(selected) % 20 == 0:
            print(len(selected), "contracts", requested, "new requests", flush=True)
    out = Path("reports/kalshi/intraday_weather_v2")
    out.mkdir(parents=True, exist_ok=True)
    (out / "all_bracket_collection.json").write_text(
        json.dumps(
            {
                "selected_contracts": len(selected),
                "new_requests": requested,
                "selection": "All listed brackets with fixed 07:00 ET entry in original forecast date range; no outcomes used",
                "scope": "Bounded first-1000-market catalog and fixed-entry windows, not complete historical books",
            },
            indent=2,
        )
    )
    print("Completed", len(selected), "contracts")


if __name__ == "__main__":
    main()
