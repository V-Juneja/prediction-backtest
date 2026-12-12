"""Preserve dated NSA index snapshots and first-observed release labels."""

import json
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_cpi_vintages import OUT, SOURCE, parse_csv

DATA = Path("data/derived/cpi_base_effects_v1/vintages.json")


def shift(month, offset):
    year, number = map(int, month.split("-"))
    total = year * 12 + number - 1 + offset
    y, m = divmod(total, 12)
    return f"{y:04d}-{m + 1:02d}"


def yoy_interval(index, base):
    """Certify the one-decimal headline despite published-index rounding."""
    current, prior = Decimal(index), Decimal(base)
    if current <= 0 or prior <= 0 or not current.is_finite() or not prior.is_finite():
        raise ValueError("Positive finite CPI indices required")
    half = Decimal(".0005")
    low = 100 * ((current - half) / (prior + half) - 1)
    high = 100 * ((current + half) / (prior - half) - 1)
    a = low.quantize(Decimal(".1"), rounding=ROUND_HALF_UP)
    b = high.quantize(Decimal(".1"), rounding=ROUND_HALF_UP)
    return {
        "unrounded_yoy": str(100 * (current / prior - 1)),
        "low": str(low),
        "high": str(high),
        "headline": str(a) if a == b else None,
    }


def main():
    collection = json.loads((OUT / "vintage_collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete vintage collection")
    requested = set(collection["dates"])
    records = {
        m["vintage"]: (p, m)
        for p, m in RawStore().iter_records(SOURCE)
        if m.get("kind") == "graph_csv" and m["vintage"] in requested
    }
    if set(records) != requested:
        raise ValueError("Missing requested snapshot")
    snapshots, releases = [], {}
    for vintage in sorted(records):
        payload, meta = records[vintage]
        observations = {}
        for date, value in parse_csv(payload, vintage):
            month = date[:7]
            if month in observations:
                raise ValueError("Duplicate monthly CPI value")
            if value in ("", "."):
                observations[month] = None
                continue
            level = Decimal(value)
            if not level.is_finite() or level <= 0:
                raise ValueError("Invalid CPI level")
            observations[month] = value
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
        for month, value in observations.items():
            if value is None or month in releases:
                continue
            base = observations.get(shift(month, -12))
            releases[month] = {
                "target": month,
                "vintage": vintage,
                "available": available,
                "index": value,
                "year_ago_index": base,
                "yoy": yoy_interval(value, base) if base else None,
                "raw_sha256": meta["sha256"],
            }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "series": "CPIAUCNS",
        "units": "Index 1982-84=100, not seasonally adjusted",
        "snapshots": snapshots,
        "first_releases": sorted(releases.values(), key=lambda r: r["target"]),
        "limitations": [
            "First-observed values in the published-vintage list, not original feed receipts",
            "Next New York midnight availability assumed",
            "One-decimal headline certified only when printed-index rounding bounds agree",
            "Missing source observations remain missing; no index interpolation",
        ],
    }
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "snapshots": len(snapshots),
                "first_releases": len(releases),
                "certified_yoy_labels": sum(
                    bool(r["yoy"] and r["yoy"]["headline"] is not None) for r in releases.values()
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
