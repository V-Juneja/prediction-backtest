"""Reported historical forecast errors and immutable predecision calendar rows."""

import csv
import hashlib
import io
import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from pp.data.store import RawStore
from scripts.extract_cpi_vintages import shift
from scripts.retail_vintage_inputs import decision

ROOT = Path("data/derived/payroll_consensus_v1")
OUT = Path("reports/kalshi/payroll_consensus_v1")
SPEC = Path("experiments/specs/payroll_consensus_v1.json")
DATES = ("2026-10-02", "2026-11-06", "2026-12-04")
SOURCE_DATA = Path("data/derived/payroll_revisions_v1/releases.json")
EXPORT_AVAILABLE = int(datetime(2023, 10, 3, tzinfo=UTC).timestamp())


def jobs(value):
    match = re.fullmatch(r"(-?\d[\d,]*(?:\.\d+)?)([KM]?)", value)
    if not match:
        raise ValueError("Unsupported numeric jobs format")
    number = Decimal(match[1].replace(",", "")) * {"": 1, "K": 1000, "M": 1000000}[match[2]]
    if number != number.to_integral_value():
        raise ValueError("Fractional jobs unsupported")
    return int(number)


def first_prints(source):
    snapshots = {r["vintage"]: r for r in source["snapshots"]}
    result = {}
    for release in source["releases"]:
        target = release["target"]
        observations = snapshots[release["release_date"]]["observations"]
        a, b = observations.get(target), observations.get(shift(target, -1))
        if a is None or b is None:
            continue
        value = (Decimal(a) - Decimal(b)) * 1000
        if value != value.to_integral_value():
            raise ValueError("Noninteger first-print jobs change")
        result[release["release_date"]] = {**release, "jobs": int(value)}
    return result


def main():
    prints = first_prints(json.loads(SOURCE_DATA.read_text()))
    by_target = {r["target"]: r for r in prints.values()}
    records = list(RawStore().iter_records("payroll_consensus_discovery_v1"))
    historical, excluded, current = [], [], []
    histories = [json.loads(p) for p, m in records if m["dataset"] == "forfac_commits"]
    if len(histories) != 1 or len(histories[0]) >= 100:
        raise ValueError("Incomplete/ambiguous calendar commit-list traversal")
    commits = histories[0]
    for payload, meta in records:
        if meta.get("kind") != "historical_calendar_csv":
            continue
        for row in csv.reader(io.StringIO(payload.decode("utf-8-sig"))):
            if len(row) != 9:
                raise ValueError("Unexpected corrected export schema")
            if row[2] != "USD" or row[4] != "Non-Farm Employment Change":
                continue
            day = datetime.strptime(row[0], "%Y.%m.%d").date().isoformat()
            source = prints.get(day)
            if source is None or jobs(row[5]) != source["jobs"]:
                excluded.append(
                    {
                        "release_date": day,
                        "reason": "first_print_conflict_or_missing",
                        "calendar_actual": row[5],
                        "first_print_jobs": source["jobs"] if source else None,
                    }
                )
                continue
            previous = by_target.get(shift(source["target"], -1))
            if previous is None or previous["available"] >= source["decision"]:
                excluded.append(
                    {"release_date": day, "reason": "missing_prior_first_print_control"}
                )
                continue
            consensus = jobs(row[6])
            historical.append(
                {
                    "target": source["target"],
                    "release_date": day,
                    "available": max(EXPORT_AVAILABLE, source["available"]),
                    "first_print_jobs": source["jobs"],
                    "consensus_jobs": consensus,
                    "control_jobs": previous["jobs"],
                    "consensus_error": source["jobs"] - consensus,
                    "control_error": source["jobs"] - previous["jobs"],
                    "calendar_sha256": meta["sha256"],
                    "first_print_sha256": source["raw_sha256"],
                }
            )
    if len({r["release_date"] for r in historical}) != len(historical):
        raise ValueError("Duplicate historical forecast report")
    for released in DATES:
        chosen = [
            (p, m)
            for p, m in records
            if m.get("release_date") == released and m.get("kind") == "immutable_calendar"
        ]
        if len(chosen) != 1:
            raise ValueError("Missing/ambiguous predecision calendar version")
        payload, meta = chosen[0]
        cutoff = decision(released)
        eligible = [
            (
                int(
                    (
                        max(
                            datetime.fromisoformat(r["commit"]["author"]["date"]),
                            datetime.fromisoformat(r["commit"]["committer"]["date"]),
                        )
                        + timedelta(hours=1)
                    ).timestamp()
                ),
                r["sha"],
            )
            for r in commits
        ]
        expected = max((available, sha) for available, sha in eligible if available <= cutoff)
        available = int(
            (
                max(
                    datetime.fromisoformat(meta["author_date"]),
                    datetime.fromisoformat(meta["committer_date"]),
                )
                + timedelta(hours=1)
            ).timestamp()
        )
        if (available, meta["sha"]) != expected:
            raise ValueError("Not latest eligible immutable calendar version")
        rows = list(csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))))
        selected = [
            r
            for r in rows
            if r["currency"] == "USD"
            and r["event"] == "Non-Farm Employment Change"
            and datetime.strptime(r["date"], "%a %b %d %Y").date().isoformat() == released
        ]
        if len(selected) != 1 or selected[0]["actual"]:
            raise ValueError("Missing unique unreleased current calendar row")
        row = selected[0]
        release = prints[released]
        previous = by_target[shift(release["target"], -1)]
        if previous["available"] >= cutoff:
            raise ValueError("Future previous first-print control")
        current.append(
            {
                "target": release["target"],
                "release_date": released,
                "decision": cutoff,
                "release_time_utc": row["time"],
                "calendar_available": available,
                "consensus_jobs": jobs(row["forecast"]),
                "control_jobs": previous["jobs"],
                "calendar_sha256": meta["sha256"],
                "commit_sha": meta["sha"],
                "first_print_jobs": release["jobs"],
                "first_print_sha256": release["raw_sha256"],
            }
        )
    ROOT.mkdir(parents=True, exist_ok=True)
    result = {
        "historical": sorted(historical, key=lambda r: r["release_date"]),
        "current": current,
        "excluded": excluded,
        "source_release_sha256": hashlib.sha256(SOURCE_DATA.read_bytes()).hexdigest(),
        "scope": "Older reconstructed exports with assumed2023 publication and immutable2026 Git receipt proxies; not authenticated original forecast panel/vintages",
    }
    (ROOT / "inputs.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "historical_pairs": len(historical),
                "excluded": len(excluded),
                "current_forecasts": len(current),
            }
        )
    )


if __name__ == "__main__":
    main()
