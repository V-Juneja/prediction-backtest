"""First-observed advance retail prints, preserving same-vintage revisions."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_retail_releases import OUT, SOURCE
from scripts.extract_cpi_vintages import shift
from scripts.retail_vintage_inputs import decision, parse_csv, retail_change

DATA = Path("data/derived/retail_nowcast_v1/releases.json")


def main():
    collection = json.loads((OUT / "release_collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete release collection")
    requested = set(collection["dates"])
    records = {
        m["vintage"]: (p, m)
        for p, m in RawStore().iter_records(SOURCE)
        if m.get("series") == "RSAFS" and m.get("kind") == "graph_csv" and m["vintage"] in requested
    }
    if set(records) != requested:
        raise ValueError("Missing requested RSAFS snapshot")
    seen = set()
    releases = []
    for number, vintage in enumerate(sorted(records)):
        payload, meta = records[vintage]
        if meta["sha256"] != collection["source_sha256"][vintage]:
            raise ValueError("Collection hash mismatch")
        obs = {
            day[:7]: value if value not in ("", ".") else None
            for day, value in parse_csv(payload, "RSAFS", vintage)
        }
        available = int(
            (datetime.fromisoformat(vintage) + timedelta(days=1))
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .timestamp()
        )
        for target, value in sorted(obs.items()):
            if value is None or target in seen:
                continue
            seen.add(target)
            if number == 0:
                continue
            prior = obs.get(shift(target, -1))
            cutoff = decision(vintage)
            releases.append(
                {
                    "target": target,
                    "release_date": vintage,
                    "available": available,
                    "decision": cutoff,
                    "index": value,
                    "previous_index_same_vintage": prior,
                    "change": retail_change(value, prior) if prior else None,
                    "raw_sha256": meta["sha256"],
                }
            )
    result = {
        "first_releases": releases,
        "initial_snapshot_is_seed_only": True,
        "scope": "First observed dated publisher releases; original intraday receipts and advance schedule vintages unverified; missing releases remain missing",
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "first_releases": len(releases),
                "certified_headlines": sum(
                    r["change"] is not None and r["change"]["headline"] is not None
                    for r in releases
                ),
                "holiday_decisions": sum(r["decision"] is None for r in releases),
            }
        )
    )


if __name__ == "__main__":
    main()
