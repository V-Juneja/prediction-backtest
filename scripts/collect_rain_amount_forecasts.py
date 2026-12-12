"""Bounded prior-12Z GFS MOS runs for the audited historical rain cohort."""

import json
import shutil
from datetime import UTC, datetime
from uuid import uuid4

import requests

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.audit_rain_amount_inputs import OUT

SOURCE = "iem_rain_amount_v1"


def main():
    days = json.loads((OUT / "input_audit.json").read_text())["days"]
    store, client = RawStore(), PoliteClient(min_interval=0.3)
    cache = {m["target_date"]: m for _, m in store.iter_records(SOURCE)}
    requested = 0
    for day in days:
        if day["target"] in cache:
            continue
        if requested >= 320 or shutil.disk_usage(".").free < 24 * 1024**3:
            raise RuntimeError("Bounded request/disk cap; rerun to resume")
        url = "https://mesonet.agron.iastate.edu/api/1/mos.json"
        params = {
            "station": "KNYC",
            "model": "GFS",
            "runtime": datetime.fromtimestamp(day["runtime"], UTC).strftime("%Y-%m-%d %H:%MZ"),
        }
        status = 200
        try:
            r = client.get(url, params=params)
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code != 404:
                raise
            r, status = exc.response, 404
        if status == 200 and not isinstance(r.json().get("data"), list):
            raise TypeError("Missing forecast data")
        store.write_raw(
            SOURCE,
            "forecast-" + uuid4().hex,
            r.content,
            {
                "url": url,
                "params": params,
                "kind": "forecast",
                "target_date": day["target"],
                "http_status": status,
                "availability": "Archive runtime only; original receipt unverified",
            },
        )
        requested += 1
        if requested % 25 == 0:
            print(requested, day["target"], flush=True)
    result = {"complete": True, "target_dates": len(days), "new_requests": requested}
    (OUT / "forecast_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
