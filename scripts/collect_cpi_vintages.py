"""Bounded publisher-hosted NSA CPI vintages, with dated-header checks."""

import csv
import io
import json
import shutil
from html.parser import HTMLParser
from pathlib import Path

from pp.data.http import PoliteClient
from pp.data.store import RawStore

SOURCE = "alfred_cpi_v1"
OUT = Path("reports/kalshi/cpi_base_effects_v1")


class VintageOptions(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.dates = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "select":
            self.active = attrs.get("name") == "form[selected_vintage_dates][]"
        if tag == "option" and self.active and "value" in attrs:
            self.dates.append(attrs["value"])

    def handle_endtag(self, tag):
        if tag == "select":
            self.active = False


def parse_csv(payload, vintage):
    rows = list(csv.reader(io.StringIO(payload.decode("utf-8-sig"))))
    if not rows or rows[0] != ["observation_date", "CPIAUCNS_" + vintage.replace("-", "")]:
        raise ValueError("Unexpected series/vintage CSV header")
    for row in rows[1:]:
        if len(row) != 2 or row[0] > vintage or not "2010-01-01" <= row[0] <= "2026-10-01":
            raise ValueError("Unexpected observation date/shape")
    return rows[1:]


def main():
    store = RawStore()
    forms = [(p, m) for p, m in store.iter_records(SOURCE) if m.get("kind") == "download_form"]
    if len(forms) != 1:
        raise ValueError("Select an explicit vintage-list snapshot")
    parser = VintageOptions()
    parser.feed(forms[0][0].decode())
    # January's snapshot has no 2010 observations. In that empty-range case
    # the graph exporter returns its full 1913-2009 history instead.
    # Preserve the diagnostic raw response, but do not relax date guards.
    dates = sorted({d for d in parser.dates if "2010-02-01" <= d <= "2026-11-10"})
    cache = {
        m["vintage"]: (p, m) for p, m in store.iter_records(SOURCE) if m.get("kind") == "graph_csv"
    }
    client = PoliteClient(min_interval=2)
    requested = 0
    for date in dates:
        if date not in cache:
            if requested >= 260 or shutil.disk_usage(".").free < 24 * 1024**3:
                raise RuntimeError("Bounded request/disk cap; rerun to resume")
            url = "https://alfred.stlouisfed.org/graph/alfredgraph.csv"
            params = {
                "id": "CPIAUCNS",
                "vintage_date": date,
                "cosd": "2010-01-01",
                "coed": "2026-10-01",
            }
            r = client.get(url, params=params)
            parse_csv(r.content, date)
            path = store.write_raw(
                SOURCE,
                "graph-" + date.replace("-", ""),
                r.content,
                {
                    "url": url,
                    "params": params,
                    "kind": "graph_csv",
                    "vintage": date,
                    "selection": "Published vintage option, NSA index, no unit transformation",
                },
            )
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            cache[date] = r.content, meta
            requested += 1
            if requested % 20 == 0:
                print(requested, date, flush=True)
        parse_csv(cache[date][0], date)
    result = {
        "complete": True,
        "vintages": len(dates),
        "dates": dates,
        "new_requests": requested,
        "vintage_list_sha256": forms[0][1]["sha256"],
        "source_sha256": {d: cache[d][1]["sha256"] for d in dates},
        "failed_alternative_routes": [
            "Large ALFRED download-form POST timed out after 30 seconds",
            "Small ALFRED download-form POST timed out after 20 seconds",
            "BLS archive HTML request returned HTTP 403; that host was not retried",
        ],
        "scope": "Publisher-hosted dated snapshots, not original browser receipt timestamps",
    }
    result["excluded_empty_observation_range_vintages"] = [
        d for d in parser.dates if "2010-01-01" <= d < "2010-02-01"
    ]
    (OUT / "vintage_collection.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps({"complete": True, "vintages": len(dates), "new_requests": requested}),
        flush=True,
    )


if __name__ == "__main__":
    main()
