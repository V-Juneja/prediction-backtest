"""Immutable repository card-file versions; explicit daily/weekly/monthly schemas."""

import csv
import io
import math
import re
from calendar import monthrange
from datetime import UTC, date, datetime, timedelta

from pp.data.store import RawStore

PATHS = {
    "daily": "data/Affinity - National - Daily.csv",
    "monthly": "data/Affinity - National - Monthly.csv",
}


def history():
    groups = {kind: {} for kind in PATHS}
    for payload, meta in RawStore().iter_records("oi_retail_discovery_v1"):
        if meta.get("kind") != "commit_list":
            continue
        kind = next((k for k, p in PATHS.items() if meta["params"].get("path") == p), None)
        if kind is None:
            continue
        page = meta["params"]["page"]
        if page in groups[kind]:
            raise ValueError("Ambiguous commit-list page snapshot")
        groups[kind][page] = (json_load(payload), meta)
    result = {}
    for kind, pages in groups.items():
        if (
            not pages
            or sorted(pages) != list(range(1, max(pages) + 1))
            or len(pages[max(pages)][0]) >= 100
        ):
            raise ValueError("Incomplete card commit history")
        if any(len(pages[p][0]) != 100 for p in pages if p < max(pages)):
            raise ValueError("Unexpected intermediate commit-list page")
        commits = []
        seen = set()
        for rows, _ in pages.values():
            for row in rows:
                sha = row["sha"]
                if not re.fullmatch("[0-9a-f]{40}", sha) or sha in seen:
                    raise ValueError("Duplicate/invalid immutable commit SHA")
                seen.add(sha)
                author = datetime.fromisoformat(row["commit"]["author"]["date"])
                committer = datetime.fromisoformat(row["commit"]["committer"]["date"])
                available = int((max(author, committer) + timedelta(hours=1)).timestamp())
                commits.append(
                    {
                        "sha": sha,
                        "kind": kind,
                        "available": available,
                        "author_date": author.isoformat(),
                        "committer_date": committer.isoformat(),
                        "path": PATHS[kind],
                    }
                )
        result[kind] = sorted(commits, key=lambda r: (r["available"], r["sha"]))
    return result


def json_load(payload):
    import json

    rows = json.loads(payload)
    if not isinstance(rows, list):
        raise TypeError("Commit list required")
    return rows


def monthly_levels(rows):
    """Complete monthly means from one immutable version; never splice versions."""
    groups = {}
    for row in rows:
        if row["level"] is not None:
            groups.setdefault(row["month"], []).append(row)
    result = {}
    for month, observations in groups.items():
        year, number = map(int, month.split("-"))
        last = date(year, number, monthrange(year, number)[1])
        frequencies = {r["frequency"] for r in observations}
        if frequencies == {"m"}:
            complete = len(observations) == 1 and observations[0]["date"] == last.isoformat()
        elif frequencies == {"d"}:
            complete = len(observations) >= 21
        elif frequencies == {"w"}:
            complete = len(observations) >= 3
        else:
            # The daily-to-weekly transition month has no frozen mixed-frequency rule.
            complete = False
        if (
            complete
            and (last - max(date.fromisoformat(r["date"]) for r in observations)).days <= 10
        ):
            result[month] = sum(r["level"] for r in observations) / len(observations)
    return result


def card_feature(rows, target, max_lag=3):
    """Latest adjacent complete months, with explicit input staleness."""
    levels = monthly_levels(rows)
    year, month = map(int, target.split("-"))
    target_index = year * 12 + month - 1
    for lag in range(max_lag + 1):
        index = target_index - lag
        current = f"{index // 12:04d}-{index % 12 + 1:02d}"
        previous = f"{(index - 1) // 12:04d}-{(index - 1) % 12 + 1:02d}"
        if current in levels and previous in levels:
            return {
                "month": current,
                "growth": 100 * math.log(levels[current] / levels[previous]),
                "lag": lag,
            }
    return None


def select(commits, cutoff):
    eligible = [r for r in commits if r["available"] <= cutoff]
    return max(eligible, key=lambda r: (r["available"], r["sha"])) if eligible else None


def parse(payload, kind, published):
    reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
    required = {"year", "month", "spend_all"} | ({"day"} if kind == "daily" else {"day_endofmonth"})
    if not required <= set(reader.fieldnames or []):
        raise ValueError("Unexpected card-version schema")
    cutoff = datetime.fromtimestamp(published, UTC).date()
    rows = []
    seen = set()
    for r in reader:
        day = date(
            int(r["year"]),
            int(r["month"]),
            int(r["day"] if kind == "daily" else r["day_endofmonth"]),
        )
        if day in seen or day > cutoff:
            raise ValueError("Duplicate or future card observation")
        seen.add(day)
        frequency = r.get("freq")
        if frequency is None:
            frequency = "m" if kind == "monthly" else ("d" if day <= date(2022, 6, 5) else "w")
        if frequency not in ({"m"} if kind == "monthly" else {"d", "w"}):
            raise ValueError("Unknown card observation frequency")
        value = None if r["spend_all"] in ("", ".", "NA") else 1 + float(r["spend_all"])
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise ValueError("Invalid normalized card index")
        rows.append(
            {
                "date": day.isoformat(),
                "month": day.strftime("%Y-%m"),
                "frequency": frequency,
                "level": value,
            }
        )
    return rows
