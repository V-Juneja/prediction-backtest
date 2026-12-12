"""Dated PPI index snapshots and precision-certified first-release changes."""

import json
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_ppi_vintages import OUT, SERIES, SOURCE, parse_csv
from scripts.extract_cpi_vintages import shift

DATA = Path("data/derived/ppi_model_v1/vintages.json")


def monthly_interval(index, base):
    current, prior = Decimal(index), Decimal(base)
    if not all(x.is_finite() and x > 0 for x in (current, prior)):
        raise ValueError("Positive finite indices required")
    half_current = Decimal(1).scaleb(current.as_tuple().exponent) / 2
    half_prior = Decimal(1).scaleb(prior.as_tuple().exponent) / 2
    if prior <= half_prior:
        raise ValueError("Invalid index precision")
    low = 100 * ((current - half_current) / (prior + half_prior) - 1)
    high = 100 * ((current + half_current) / (prior - half_prior) - 1)
    a, b = (x.quantize(Decimal(".1"), rounding=ROUND_HALF_UP) for x in (low, high))
    return {
        "raw_change": str(100 * (current / prior - 1)),
        "low": str(low),
        "high": str(high),
        "headline": str(abs(a) if a == 0 else a) if a == b else None,
    }


def extract(records):
    snapshots, releases = {}, {}
    for series in SERIES:
        selected = sorted(
            (m["vintage"], p, m)
            for p, m in records
            if m.get("kind") == "graph_csv" and m.get("series") == series
        )
        snapshots[series], releases[series] = [], []
        seen = set()
        for number, (vintage, payload, meta) in enumerate(selected):
            values = {}
            for day, value in parse_csv(payload, series, vintage):
                if value in ("", "."):
                    values[day[:7]] = None
                else:
                    index = Decimal(value)
                    if not index.is_finite() or index <= 0:
                        raise ValueError("Invalid PPI index")
                    values[day[:7]] = value
            available = int(
                (datetime.fromisoformat(vintage) + timedelta(days=1))
                .replace(tzinfo=ZoneInfo("America/New_York"))
                .timestamp()
            )
            snapshot = {
                "vintage": vintage,
                "available": available,
                "observations": values,
                "raw_sha256": meta["sha256"],
            }
            snapshots[series].append(snapshot)
            for target, value in sorted(values.items()):
                if value is None or target in seen:
                    continue
                seen.add(target)
                # Initial history is a left-truncated archive, not first-release proof.
                if number == 0:
                    continue
                base = values.get(shift(target, -1))
                releases[series].append(
                    {
                        "target": target,
                        "vintage": vintage,
                        "available": available,
                        "index": value,
                        "previous_index_same_vintage": base,
                        "change": monthly_interval(value, base) if base else None,
                        "raw_sha256": meta["sha256"],
                    }
                )
    return {
        "snapshots": snapshots,
        "first_releases": releases,
        "limitations": [
            "Initial snapshot seeds history and cannot certify first releases",
            "First appearance in publisher vintage list, not authenticated feed receipts",
            "Availability assumed at next New York midnight",
            "Printed precision is propagated; ambiguous one-decimal changes are not labels",
            "Previous-month denominator is from the same first-release snapshot, including then-known revisions",
        ],
    }


def main():
    collection = json.loads((OUT / "vintage_collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete collection")
    records = [(p, m) for p, m in RawStore().iter_records(SOURCE) if m.get("kind") == "graph_csv"]
    expected = {(s, v) for s, dates in collection["series"].items() for v in dates}
    actual = {(m["series"], m["vintage"]) for _, m in records}
    if actual != expected or len(records) != len(expected):
        raise ValueError("Dated snapshot membership mismatch")
    for _, meta in records:
        if meta["sha256"] != collection["source_sha256"][meta["series"] + ":" + meta["vintage"]]:
            raise ValueError("Collection hash mismatch")
    result = extract(records)
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                s: {
                    "snapshots": len(result["snapshots"][s]),
                    "first_releases": len(result["first_releases"][s]),
                    "certified_monthly_labels": sum(
                        r["change"] is not None and r["change"]["headline"] is not None
                        for r in result["first_releases"][s]
                    ),
                }
                for s in SERIES
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
