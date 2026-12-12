"""Bounded Central Park routine/special METAR archive for weather research.

Observation-valid time is not an independently verified publication timestamp.
This is NOT the delayed one-minute ASOS product.
"""

import csv
import io
import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore

URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
PARAMS = {
    "station": "NYC",
    "data": ["tmpf", "dwpf", "sknt", "drct", "p01i"],
    "year1": 2026,
    "month1": 4,
    "day1": 14,
    "year2": 2026,
    "month2": 9,
    "day2": 30,
    "tz": "Etc/UTC",
    "format": "onlycomma",
    "latlon": "no",
    "elev": "no",
    "missing": "M",
    "trace": "T",
    "direct": "no",
    "report_type": ["3", "4"],
}


def main():
    store = RawStore()
    records = list(store.iter_records("iem_asos"))
    match = [(p, m) for p, m in records if m["url"] == URL and m["params"] == PARAMS]
    if match:
        payload, _meta = match[-1]
    else:
        r = PoliteClient(min_interval=0.5).get(URL, params=PARAMS)
        payload = r.content
        rows = list(csv.DictReader(io.StringIO(payload.decode())))
        if not rows or not {"station", "valid", "tmpf"} <= set(rows[0]):
            raise ValueError("Invalid ASOS CSV schema")
        store.write_raw(
            "iem_asos",
            "asos-" + uuid4().hex,
            payload,
            {
                "url": URL,
                "params": PARAMS,
                "product": "routine and special METAR, report types 3/4; not 1-minute ASOS",
                "availability": "unverified original delivery times",
            },
        )
    rows = list(csv.DictReader(io.StringIO(payload.decode())))
    result = {
        "source_url": URL,
        "params": PARAMS,
        "rows": len(rows),
        "station_codes": sorted({r["station"] for r in rows}),
        "first_valid": min(r["valid"] for r in rows),
        "last_valid": max(r["valid"] for r in rows),
        "caveats": [
            "Valid time is observation time, not ingestion/publication",
            "Retrospective archive can contain corrections",
            "ASOS temperature is not the contractual Weather Company settlement series",
            "Do not substitute the delayed 1-minute archive for intraday availability",
        ],
    }
    out = Path("reports/kalshi/intraday_weather_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "observation_collection.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
