"""Extract only dated presidential tables, preserving first observable report date."""

import html
import json
import re
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.collect_electoral_vote_reports import OUT, SOURCE

DATA = Path("data/derived/poll_aggregation_v1/polls.json")


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables, self.table, self.row, self.cell = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            if self.table is not None:
                raise ValueError("Nested poll table")
            self.table = []
        elif tag == "tr" and self.table is not None:
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell.split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.table is not None:
            self.tables.append(self.table)
            self.table = None


def parse(payload, report_date):
    text = payload.decode("utf-8")
    headings = list(re.finditer(r"<h4\b[^>]*>.*?</h4>", text, re.DOTALL | re.IGNORECASE))
    chosen = []
    for i, heading in enumerate(headings):
        label = " ".join(html.unescape(re.sub("<[^>]+>", " ", heading[0])).split())
        if label == "Today's Presidential Polls":
            expected = datetime.fromisoformat(report_date).strftime("%b%d")
            if "/Items/" + expected + "-" not in heading[0]:
                raise ValueError("Report date/heading linkage mismatch")
            chosen.append(
                text[
                    heading.end() : headings[i + 1].start() if i + 1 < len(headings) else len(text)
                ]
            )
    if not chosen:
        return [], "no_presidential_heading"
    if len(chosen) != 1:
        raise ValueError("Duplicate presidential section")
    parser = Tables()
    parser.feed(chosen[0])
    poll_tables = [t for t in parser.tables if t and t[0] and t[0][0] == "State"]
    if len(poll_tables) != 1:
        raise ValueError("Expected one presidential table")
    rows = poll_tables[0]
    if not rows or rows[0] != [
        "State",
        "Kamala Harris",
        "Donald Trump",
        "Start",
        "End",
        "Pollster",
    ]:
        raise ValueError("Unexpected candidate or table schema")
    polls = []
    for row in rows[1:]:
        if len(row) != 6:
            raise ValueError("Unexpected poll row shape")
        dem, gop = [float(x.removesuffix("%")) for x in row[1:3]]
        if not 0 <= dem <= 100 or not 0 <= gop <= 100 or dem + gop > 101:
            raise ValueError("Invalid vote shares")
        start, end = [
            datetime.strptime(x + " 2024", "%b %d %Y").date().isoformat() for x in row[3:5]
        ]
        if not start <= end <= report_date:
            raise ValueError("Future or inverted fieldwork")
        polls.append(
            {
                "state": row[0],
                "dem_pct": dem,
                "gop_pct": gop,
                "start_date": start,
                "end_date": end,
                "pollster": row[5],
                "report_date": report_date,
                "sample_size": None,
            }
        )
    return polls, "parsed"


def main():
    collection = json.loads((OUT / "report_collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete report collection")
    records = {
        m["report_date"]: (p, m)
        for p, m in RawStore().iter_records(SOURCE)
        if m.get("kind") == "daily_report"
    }
    if set(records) != set(collection["dates"]):
        raise ValueError("Unexpected report membership")
    seen, diagnostics = {}, {}
    for report_date in sorted(records):
        payload, meta = records[report_date]
        if meta["sha256"] != collection["raw_sha256"][report_date]:
            raise ValueError("Collection hash mismatch")
        polls, status = parse(payload, report_date)
        diagnostics[report_date] = {"status": status, "rows": len(polls)}
        for poll in polls:
            key = tuple(
                poll[k]
                for k in ("state", "pollster", "start_date", "end_date", "dem_pct", "gop_pct")
            )
            if key in seen:
                continue
            available = int(
                (datetime.fromisoformat(report_date) + timedelta(days=1))
                .replace(tzinfo=ZoneInfo("America/New_York"))
                .timestamp()
            )
            seen[key] = dict(poll, available=available, raw_sha256=meta["sha256"])
    result = {
        "polls": list(seen.values()),
        "report_diagnostics": diagnostics,
        "scope": "First observable dated report in fixed September-November window; absence before this window is not established. No fieldwork-end availability shortcut; sample sizes unavailable in these tables.",
    }
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "reports": len(records),
                "unique_poll_rows": len(seen),
                "states": len({p["state"] for p in seen.values()}),
            }
        )
    )


if __name__ == "__main__":
    main()
