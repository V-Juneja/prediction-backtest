"""Collect every fixed source slot; preserve missing PDFs without inventing states."""

import json
import argparse
import shutil
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from pp.data.http import PoliteClient
from pp.data.store import RawStore


def main():
    spec = json.loads(Path("experiments/specs/nba_injury_sources_v1.json").read_text())
    parser = argparse.ArgumentParser()
    parser.add_argument("--calibration", action="store_true")
    if parser.parse_args().calibration:
        spec.update(start_date="2025-12-22", end_date="2025-12-29", slots_eastern=["11_00AM"], source="nba_injury_calibration_v1", selection="All December 22-29 2025 11AM reports; earlier status-playing calibration, no price selection")
    source = spec["source"]
    store, client = RawStore(), PoliteClient(min_interval=1)
    cache = {m["url"]: (p, m) for p, m in store.iter_records(source)}
    requests = 0
    day, end = date.fromisoformat(spec["start_date"]), date.fromisoformat(spec["end_date"])
    while day <= end:
        for slot in spec["slots_eastern"]:
            url = f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{day}_{slot}.pdf"
            if url not in cache:
                if requests >= spec["max_requests"] or shutil.disk_usage(".").free < spec["minimum_free_gib"] * 1024**3:
                    raise RuntimeError("Bounded request/disk guard")
                response = client.get(url)
                if response.status_code != 404:
                    response.raise_for_status()
                    if not response.content.startswith(b"%PDF"):
                        raise ValueError("Expected official PDF")
                meta = {"url": url, "params": {}, "kind": "official_injury_report", "report_date": str(day), "slot": slot, "http_status": response.status_code, "selection": spec["selection"]}
                store.write_raw(source, "report-" + uuid4().hex, response.content, meta)
                cache[url] = response.content, meta
                requests += 1
        print(day, "new_requests", requests, flush=True)
        day += timedelta(days=1)
    print("complete requests", requests, flush=True)


if __name__ == "__main__":
    main()
