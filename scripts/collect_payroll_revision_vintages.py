"""Bounded PAYEMS vintage snapshots for first-release payroll revisions."""

import json
import shutil
from pathlib import Path

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.collect_cpi_vintages import VintageOptions
from scripts.retail_vintage_inputs import parse_csv

SOURCE = "alfred_payroll_revision_v1"
OUT = Path("reports/kalshi/payroll_revisions_v1")


def main():
    store = RawStore()
    forms = [
        (p, m)
        for p, m in store.iter_records("alfred_payroll_revision_v1")
        if m.get("series") == "PAYEMS" and m.get("kind") == "download_form"
    ]
    if len(forms) != 1:
        raise ValueError("Select one retail vintage-list snapshot")
    parser = VintageOptions()
    parser.feed(forms[0][0].decode())
    dates = sorted({d for d in parser.dates if "2015-01-01" <= d <= "2026-12-04"})
    cache = {
        m["vintage"]: (p, m)
        for p, m in store.iter_records(SOURCE)
        if m.get("kind") == "graph_csv" and m.get("series") == "PAYEMS"
    }
    client = PoliteClient(min_interval=2)
    requests = 0
    for vintage in dates:
        if vintage not in cache:
            if requests >= 180 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            url = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
            params = {
                "id": "PAYEMS",
                "vintage_date": vintage,
                "cosd": "2010-01-01",
                "coed": "2026-11-30",
            }
            r = client.get(url, params=params)
            parse_csv(r.content, "PAYEMS", vintage)
            path = store.write_raw(
                SOURCE,
                "PAYEMS-" + vintage.replace("-", ""),
                r.content,
                {
                    "url": url,
                    "params": params,
                    "kind": "graph_csv",
                    "series": "PAYEMS",
                    "vintage": vintage,
                },
            )
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            cache[vintage] = r.content, meta
            requests += 1
            if requests % 20 == 0:
                print(requests, vintage, flush=True)
        parse_csv(cache[vintage][0], "PAYEMS", vintage)
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "complete": True,
        "vintages": len(dates),
        "dates": dates,
        "new_requests": requests,
        "vintage_list_sha256": forms[0][1]["sha256"],
        "source_sha256": {d: cache[d][1]["sha256"] for d in dates},
        "scope": "Dated PAYEMS releases; reconstruct revisions between successive published vintages, never latest-revised histories",
    }
    (OUT / "release_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("complete", "vintages", "new_requests")}), flush=True)


if __name__ == "__main__":
    main()
