"""Fixed-period, station-matched NOAA daily climate normals in Fahrenheit."""

import json
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore

URL = "https://www.ncei.noaa.gov/access/services/data/v1"
PARAMS = {
    "dataset": "normals-daily-1991-2020",
    "stations": "USW00094728",
    "dataTypes": "DLY-TMAX-NORMAL,DLY-TMIN-NORMAL",
    "format": "json",
    "units": "standard",
    "startDate": "0001-01-01",
    "endDate": "9996-12-31",
}


def main():
    store = RawStore()
    found = [
        (p, m)
        for p, m in store.iter_records("noaa_normals")
        if m["url"] == URL and m["params"] == PARAMS
    ]
    if found:
        payload, _meta = found[-1]
    else:
        response = PoliteClient(min_interval=0.5).get(URL, params=PARAMS)
        payload = response.content
        data = json.loads(payload)
        if not isinstance(data, list) or len(data) < 365:
            raise ValueError("Incomplete normal calendar")
        store.write_raw(
            "noaa_normals",
            "normals-" + uuid4().hex,
            payload,
            {
                "url": URL,
                "params": PARAMS,
                "units": "standard / degrees Fahrenheit",
                "period": "1991-2020",
                "initial_publication_year": 2021,
                "current_version_not_original_issue": True,
            },
        )
    data = json.loads(payload)
    for row in data:
        for k in ("DLY-TMAX-NORMAL", "DLY-TMIN-NORMAL"):
            if not -50 < float(row[k]) < 150:
                raise ValueError("Normal unit/range mismatch")
    out = Path("reports/kalshi/intraday_weather_v1")
    out.mkdir(parents=True, exist_ok=True)
    (out / "normals_collection.json").write_text(
        json.dumps(
            {
                "rows": len(data),
                "station": "USW00094728",
                "units": "Fahrenheit",
                "normal_period": "1991-2020",
                "initial_release": 2021,
                "caveat": "Current retrieval of an older normal set; original 2021 file version not independently archived",
            },
            indent=2,
        )
    )
    print("Verified", len(data), "daily normal rows; sample", data[0])


if __name__ == "__main__":
    main()
