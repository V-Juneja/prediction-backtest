"""Extract only opening seeds from official schedule article snapshots."""

import json
import re
from html import unescape
from pathlib import Path

from pp.data.store import RawStore
from scripts.kalshi_nba_series_model import NAMES

ALIASES = dict(NAMES, **{"Los Angeles Lakers": "LAL", "Los Angeles": "LAL", "LA Clippers": "LAC"})


def extract(text):
    text = unescape(text)
    start = re.search(
        r"^\s*>?\s*(?:First round|Eastern Conference First Round)\s*$",
        text,
        re.MULTILINE | re.IGNORECASE,
    )
    if start is None:
        raise ValueError("Missing explicit first-round section")
    rows = re.findall(
        r"^\s*\(([1-8])\) ([A-Za-z .]+?) vs\. \(([1-8])\) ([A-Za-z .]+?)\s*$",
        text[start.end() :],
        re.MULTILINE,
    )
    if len(rows) != 8:
        raise ValueError("Eight first-round pairs required")
    conferences = {}
    for name, pairs in [("East", rows[:4]), ("West", rows[4:])]:
        seeds = {}
        for a, team_a, b, team_b in pairs:
            if int(a) + int(b) != 9:
                raise ValueError("Unexpected first-round seeding")
            for seed, team in [(a, team_a), (b, team_b)]:
                if seed in seeds or team.strip() not in ALIASES:
                    raise ValueError("Duplicate seed or unknown team")
                seeds[seed] = ALIASES[team.strip()]
        if set(seeds) != set("12345678") or len(set(seeds.values())) != 8:
            raise ValueError("Incomplete conference")
        conferences[name] = seeds
    if len({v for seeds in conferences.values() for v in seeds.values()}) != 16:
        raise ValueError("Team appears in both conferences")
    return conferences


def main():
    result = {}
    for payload, meta in RawStore().iter_records("nba_brackets_v1"):
        if meta.get("kind") != "schedule_html":
            continue
        match = re.search(
            r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', payload.decode(), re.DOTALL
        )
        if not match:
            raise ValueError("Missing official article data")
        text = json.loads(match[1])["props"]["pageProps"]["article"]["contentText"]
        season = str(meta["season"])
        if season in result:
            raise ValueError("Select an explicit source vintage")
        result[season] = {
            "conferences": extract(text),
            "source_url": meta["url"],
            "raw_sha256": meta["sha256"],
            "retrieved_at": meta["fetched_at"],
            "limitation": "Retrospective first-round seed reconstruction; original publication snapshots unverified",
        }
    if set(result) != {"2025", "2026"}:
        raise ValueError("Both source seasons required")
    out = Path("data/derived/nba_championship_v1/brackets.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({season: row["conferences"] for season, row in result.items()}))


if __name__ == "__main__":
    main()
