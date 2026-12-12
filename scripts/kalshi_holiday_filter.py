"""Original #54: fixed holiday-avoidance overlay, not a book-fill model."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, simulate

OUT = Path("reports/kalshi/holiday_filter_v1")
SPEC = Path("experiments/specs/holiday_filter_v1.json")
NY = ZoneInfo("America/New_York")


class HolidayParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.capture_caption = False

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.table = {"caption": "", "rows": []}
        if self.table is None:
            return
        if tag == "caption":
            self.capture_caption = True
        if tag == "tr":
            self.row = []
        if tag == "td":
            self.cell = ""

    def handle_data(self, data):
        if self.capture_caption and self.table is not None:
            self.table["caption"] += data
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag == "caption":
            self.capture_caption = False
        if tag == "td" and self.row is not None:
            self.row.append(self.cell)
            self.cell = None
        if tag == "tr" and self.table is not None and self.row:
            self.table["rows"].append(self.row)
            self.row = None
        if tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def parse_calendar(html):
    parser = HolidayParser()
    parser.feed(html)
    holidays = {}
    years = set()
    for table in parser.tables:
        match = re.fullmatch(r"\s*(\d{4}) Holiday Schedule\s*", table["caption"])
        if not match:
            continue
        year = int(match[1])
        if not 2020 <= year <= 2027:
            continue
        years.add(year)
        national_count = 0
        for cells in table["rows"]:
            if len(cells) != 2:
                raise ValueError("Invalid holiday row")
            label = " ".join(cells[1].split())
            if "Inauguration" in label:
                continue
            # Remove footnote markers, never day digits.
            date = cells[0].replace("*", "").strip()
            actual_year = year - 1 if "New Year" in label and "December" in date else year
            parsed = datetime.strptime(f"{date} {actual_year}", "%A, %B %d %Y").date()
            if parsed.strftime("%A") != date.split(",")[0]:
                raise ValueError("Holiday weekday/year conflict")
            holidays[parsed.isoformat()] = label
            national_count += 1
        if 2021 <= year <= 2026 and national_count != 11:
            raise ValueError("Incomplete nationwide annual holiday schedule")
    if not set(range(2021, 2027)) <= years:
        raise ValueError("Missing annual calendar")
    return holidays


def blocked_dates(holidays):
    blocked = set(holidays)
    for text in holidays:
        day = datetime.fromisoformat(text).date() - timedelta(days=1)
        while day.weekday() >= 5 or day.isoformat() in holidays:
            day -= timedelta(days=1)
        blocked.add(day.isoformat())
    return blocked


def local_date(ts):
    return datetime.fromtimestamp(ts, UTC).astimezone(NY).date().isoformat()


def exported_orders(rows, strategy):
    result = defaultdict(list)
    for row in rows:
        if row["strategy"] != strategy:
            continue
        if row.get("exit_is_trade"):
            raise ValueError("Only settlement cohorts supported")
        legs = tuple(
            Leg(leg["ticker"], leg["side"], leg["entry_price"], leg["unit_exit_value"])
            for leg in row["legs_detail"]
        )
        if len(legs) != 1:
            raise ValueError("Only single-leg cohorts supported")
        result[row["split"]].append(
            Order(strategy, row["event"], row["entered"], row["exited"], legs)
        )
    return result


def main():
    spec = json.loads(SPEC.read_text())
    records = list(RawStore().iter_records("opm_calendar"))
    payload, meta = records[-1]
    holidays = parse_calendar(payload.decode())
    blocked = blocked_dates(holidays)
    results, trades, excluded, source_hashes = [], [], [], {}
    for folder, strategy in spec["input_signals"]:
        path = Path("reports/kalshi") / folder / "trades.json"
        source_hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        cohorts = exported_orders(json.loads(path.read_text()), strategy)
        if not cohorts:
            raise ValueError(f"No source cohort {folder} {strategy}")
        for split, orders in sorted(cohorts.items()):
            kept = [o for o in orders if local_date(o.entered) not in blocked]
            excluded.extend(
                {
                    "source": folder,
                    "base_strategy": strategy,
                    "event": o.event,
                    "entered": o.entered,
                    "local_date": local_date(o.entered),
                    "split": split,
                }
                for o in orders
                if local_date(o.entered) in blocked
            )
            for mode, selected in [
                ("unfiltered_control", orders),
                ("avoid_holiday_and_prior_weekday", kept),
            ]:
                name = f"{folder}:{strategy}:{mode}"
                for slip in spec["slippage_per_entry"]:
                    stats, rows = simulate(
                        [replace(o, strategy=name) for o in selected], slippage=slip
                    )
                    if mode == "unfiltered_control" and slip == 0:
                        original = [
                            row
                            for row in json.loads(path.read_text())
                            if row["strategy"] == strategy and row["split"] == split
                        ]
                        if (
                            stats["trades"] != len(original)
                            or abs(stats["net"] - sum(row["net"] for row in original)) > 1e-6
                        ):
                            raise ValueError(
                                "Unfiltered reconstruction changed the original cohort"
                            )
                    stats.update(model=name, split=split, slippage=slip)
                    results.append(stats)
                    if slip == 0:
                        trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "original_ids": [54],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "source_sha256": source_hashes,
        "calendar_raw_sha256": meta["sha256"],
        "calendar_source_url": meta["url"],
        "holidays": holidays,
        "excluded_signals": len(excluded),
        "limitations": spec["limitations"],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("excluded_signals", excluded),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print("Replayed", len(results), "groups;", len(excluded), "signals excluded")


if __name__ == "__main__":
    main()
