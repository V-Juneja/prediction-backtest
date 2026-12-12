"""Bounded dated publisher PPI snapshots for original #46 input preparation."""

import csv
import io
import json
import shutil
from datetime import date
from pathlib import Path

from pp.data.http import PoliteClient
from pp.data.store import RawStore
from scripts.collect_cpi_vintages import VintageOptions

SOURCE = "alfred_ppi_v1"
OUT = Path("reports/kalshi/ppi_model_v1")
SERIES = ("PPIFIS", "PPIDES", "WPSID61")


def parse_csv(payload, series, vintage):
    date.fromisoformat(vintage)
    rows = list(csv.reader(io.StringIO(payload.decode("utf-8-sig"))))
    if not rows or rows[0] != ["observation_date", series + "_" + vintage.replace("-", "")]:
        raise ValueError("Unexpected series/vintage CSV header")
    seen = set()
    for row in rows[1:]:
        if len(row) != 2:
            raise ValueError("Unexpected row shape")
        observed = date.fromisoformat(row[0])
        if (
            observed.day != 1
            or row[0] in seen
            or not "2010-01-01" <= row[0] <= min(vintage, "2026-10-01")
        ):
            raise ValueError("Unexpected observation date")
        seen.add(row[0])
    return rows[1:]


def main():
    store = RawStore()
    forms = {}
    cache = {}
    for p, m in store.iter_records(SOURCE):
        if m.get("kind") == "download_form":
            if m["series"] in forms:
                raise ValueError("Ambiguous vintage-list snapshot")
            forms[m["series"]] = p, m
        elif m.get("kind") == "graph_csv":
            key = m["series"], m["vintage"]
            if key in cache:
                raise ValueError("Duplicate dated snapshot")
            cache[key] = p, m
    selections = {}
    for series in SERIES:
        parser = VintageOptions()
        parser.feed(forms[series][0].decode())
        selections[series] = sorted({d for d in parser.dates if "2015-03-01" <= d <= "2026-11-13"})
        if not selections[series]:
            raise ValueError("No published vintage options")
    client = PoliteClient(min_interval=2)
    requested = 0
    hashes = {}
    # Traverse chronologically across sources so an interrupted collection is useful.
    for vintage, series in sorted((v, s) for s, dates in selections.items() for v in dates):
        key = series, vintage
        if key not in cache:
            if requested >= 500 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            url = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
            params = {
                "id": series,
                "vintage_date": vintage,
                "cosd": "2010-01-01",
                "coed": "2026-10-01",
            }
            r = client.get(url, params=params)
            parse_csv(r.content, series, vintage)
            path = store.write_raw(
                SOURCE,
                "graph-" + series + "-" + vintage.replace("-", ""),
                r.content,
                {
                    "url": url,
                    "params": params,
                    "kind": "graph_csv",
                    "series": series,
                    "vintage": vintage,
                },
            )
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            cache[key] = r.content, meta
            requested += 1
            if requested % 20 == 0:
                print(requested, series, vintage, flush=True)
        parse_csv(cache[key][0], series, vintage)
        hashes[series + ":" + vintage] = cache[key][1]["sha256"]
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "complete": True,
        "series": selections,
        "snapshots": len(hashes),
        "new_requests": requested,
        "source_sha256": hashes,
        "vintage_list_sha256": {s: forms[s][1]["sha256"] for s in SERIES},
        "scope": "Dated publisher inputs only; no price replay or profitable-strategy claim",
    }
    (OUT / "vintage_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ("complete", "snapshots", "new_requests")}), flush=True)


if __name__ == "__main__":
    main()
