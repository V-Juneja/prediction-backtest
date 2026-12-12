"""Fixed as-of vehicle/fuel snapshots before each historical retail decision."""

import json
import shutil
from datetime import UTC, datetime, timedelta

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.collect_retail_releases import OUT, SOURCE
from scripts.extract_retail_releases import DATA
from scripts.retail_vintage_inputs import parse_csv


def main():
    data = json.loads(DATA.read_text())
    dates = sorted(
        {
            (datetime.fromtimestamp(r["decision"], UTC).date() - timedelta(days=1)).isoformat()
            for r in data["first_releases"]
            if r["decision"] is not None
        }
    )
    store = RawStore()
    cache = {
        (m["series"], m["vintage"]): (p, m)
        for p, m in store.iter_records(SOURCE)
        if m.get("kind") == "graph_csv"
    }
    client = PoliteClient(min_interval=2)
    requested = 0
    hashes = {}
    for vintage in dates:
        for series in ("TOTALSA", "GASREGW"):
            key = series, vintage
            if key not in cache:
                if requested >= 200 or shutil.disk_usage(".").free < 24 * 1024**3:
                    raise RuntimeError("Bounded request/disk cap; rerun to resume")
                url = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
                params = {
                    "id": series,
                    "vintage_date": vintage,
                    "cosd": "2010-01-01",
                    "coed": "2026-11-30",
                }
                r = client.get(url, params=params)
                path = store.write_raw(
                    SOURCE,
                    series + "-" + vintage.replace("-", ""),
                    r.content,
                    {
                        "url": url,
                        "params": params,
                        "kind": "graph_csv",
                        "series": series,
                        "vintage": vintage,
                        "selection": "Day before decision date; following New York midnight availability required",
                    },
                )
                parse_csv(r.content, series, vintage)
                meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
                cache[key] = r.content, meta
                requested += 1
                if requested % 20 == 0:
                    print(requested, series, vintage, flush=True)
            parse_csv(cache[key][0], series, vintage)
            hashes[series + ":" + vintage] = cache[key][1]["sha256"]
    result = {
        "complete": True,
        "dates": dates,
        "snapshots": len(hashes),
        "new_requests": requested,
        "source_sha256": hashes,
        "scope": "Calendar-date ALFRED as-of vehicle/fuel data, preceding decision-day vintage; no latest-revised substitution",
    }
    (OUT / "component_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("complete", "snapshots", "new_requests")}), flush=True)


if __name__ == "__main__":
    main()
