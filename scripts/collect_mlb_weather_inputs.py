"""Bounded official schedules and issued airport MOS; never final-feed weather."""

import json
import shutil
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore

SOURCE = "mlb_weather_inputs_v1"


def main():
    spec = json.loads(Path("experiments/specs/mlb_weather_v1.json").read_text())
    store, client = RawStore(), PoliteClient(min_interval=1)
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): p for p, m in store.iter_records(SOURCE)}
    requests = 0

    def fetch(url, params, kind):
        nonlocal requests
        key = url, json.dumps(params, sort_keys=True)
        if key in cache:
            return cache[key]
        if requests >= 45 or shutil.disk_usage(".").free < 24 * 1024**3:
            raise RuntimeError("Bounded collection guard")
        response = client.get(url, params=params)
        response.raise_for_status()
        if len(response.content) > 30 * 1024**2:
            raise RuntimeError("Unexpectedly large payload; narrow source request")
        store.write_raw(SOURCE, kind + "-" + uuid4().hex, response.content, {"url": url, "params": params, "kind": kind})
        requests += 1
        cache[key] = response.content
        return response.content

    for year in range(2022, 2027):
        payload = fetch("https://statsapi.mlb.com/api/v1/schedule", {"sportId": 1, "startDate": f"{year}-01-01", "endDate": f"{year}-12-31", "gameType": "R"}, "official_season_schedule")
        value = json.loads(payload)
        print("schedule", year, "games", sum(len(d["games"]) for d in value["dates"]), flush=True)
    for year in spec["training_seasons"] + [spec["evaluation_season"]]:
        for month in range(3, 11):
            next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
            payload = fetch("https://mesonet.agron.iastate.edu/cgi-bin/request/mos.py", {"station": spec["weather_station"], "model": "GFS", "sts": f"{year}-{month:02d}-01T00:00Z", "ets": f"{next_year}-{next_month:02d}-01T00:00Z", "format": "csv"}, "issued_mos_month")
            if not payload.startswith(b"runtime,ftime,model,"):
                raise ValueError("Expected issued MOS CSV schema")
            print("mos", year, month, "bytes", len(payload), flush=True)
    print("complete new_requests", requests, flush=True)


if __name__ == "__main__":
    main()
