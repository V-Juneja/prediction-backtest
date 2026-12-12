"""First-report revision labels reconstructed from consecutive release snapshots."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_payroll_revision_vintages import OUT, SOURCE
from scripts.extract_cpi_vintages import shift
from scripts.payroll_revision_inputs import combined_revision
from scripts.retail_vintage_inputs import decision, parse_csv

DATA = Path("data/derived/payroll_revisions_v1/releases.json")


def build(snapshots):
    releases, ignored = [], []
    previous = None
    for snapshot in sorted(snapshots, key=lambda r: r["vintage"]):
        observations = snapshot["observations"]
        target = max(month for month, value in observations.items() if value is not None)
        if previous is None:
            previous = dict(snapshot, target=target)
            continue
        if target <= previous["target"]:
            ignored.append({"vintage": snapshot["vintage"], "reason": "no_new_latest_month"})
            continue
        contiguous = previous["target"] == shift(target, -1)
        revision = (
            combined_revision(observations, previous["observations"], target)
            if contiguous
            else None
        )
        releases.append(
            {
                "target": target,
                "release_date": snapshot["vintage"],
                "available": snapshot["available"],
                "decision": decision(snapshot["vintage"]),
                "revision_thousands": revision,
                "raw_sha256": snapshot["raw_sha256"],
                "previous_release_date": previous["vintage"],
                "previous_release_sha256": previous["raw_sha256"],
                "consecutive_target_months": contiguous,
            }
        )
        previous = dict(snapshot, target=target)
    return releases, ignored


def main():
    collection = json.loads((OUT / "release_collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete payroll vintage collection")
    requested = set(collection["dates"])
    snapshots = []
    seen = set()
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("kind") != "graph_csv" or meta.get("series") != "PAYEMS":
            continue
        vintage = meta["vintage"]
        if vintage not in requested:
            continue
        if vintage in seen or meta["sha256"] != collection["source_sha256"][vintage]:
            raise ValueError("Duplicate/mismatched payroll source vintage")
        seen.add(vintage)
        rows = parse_csv(payload, "PAYEMS", vintage)
        if any(datetime.fromisoformat(day).day != 1 for day, _ in rows):
            raise ValueError("Payroll levels must be monthly")
        observations = {day[:7]: value if value not in ("", ".") else None for day, value in rows}
        available = int(
            (datetime.fromisoformat(vintage) + timedelta(days=1))
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .timestamp()
        )
        snapshots.append(
            {
                "vintage": vintage,
                "available": available,
                "observations": observations,
                "raw_sha256": meta["sha256"],
            }
        )
    if seen != requested:
        raise ValueError("Missing requested payroll snapshots")
    releases, ignored = build(snapshots)
    result = {
        "releases": releases,
        "snapshots": sorted(snapshots, key=lambda r: r["vintage"]),
        "ignored_vintages": ignored,
        "initial_snapshot_seed_only": True,
        "scope": "First observed report snapshots; missing release months are not bridged. Original publication receipts/calendars unverified.",
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "releases": len(releases),
                "certified_revisions": sum(r["revision_thousands"] is not None for r in releases),
                "ignored_no_new_month": len(ignored),
            }
        )
    )


if __name__ == "__main__":
    main()
