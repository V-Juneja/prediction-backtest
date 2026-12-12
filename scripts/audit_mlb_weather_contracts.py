"""Exact original-start and named-team mapping before any entry-price collection."""

import json
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.extract_mlb_weather_inputs import OUT, utc

NAMES = {108: "Los Angeles A", 109: "Arizona", 110: "Baltimore", 111: "Boston", 112: "Chicago C", 113: "Cincinnati", 114: "Cleveland", 115: "Colorado", 116: "Detroit", 117: "Houston", 118: "Kansas City", 119: "Los Angeles D", 120: "Washington", 121: "New York M", 133: "Athletics", 134: "Pittsburgh", 135: "San Diego", 136: "Seattle", 137: "San Francisco", 138: "St. Louis", 139: "Tampa Bay", 140: "Texas", 141: "Toronto", 142: "Minnesota", 143: "Philadelphia", 144: "Atlanta", 145: "Chicago WS", 146: "Miami", 147: "New York Y", 158: "Milwaukee"}
PATTERN = re.compile(r"If (Chicago C|Chicago WS) wins the (.+?) professional baseball game originally scheduled for ([A-Z][a-z]{2} \d{1,2}, 2026) at (\d{1,2}:\d{2} [AP]M) (EDT|EST), then the market resolves to Yes\.")


def parse_rule(primary):
    match = PATTERN.fullmatch(" ".join(primary.split()))
    if not match:
        return None
    local = datetime.strptime(match[3] + " " + match[4], "%b %d, %Y %I:%M %p").replace(tzinfo=ZoneInfo("America/New_York"))
    if local.tzname() != match[5]:
        raise ValueError("Contract timezone abbreviation conflicts with date")
    return match[1], match[2], local.astimezone(ZoneInfo("UTC"))


def main():
    inputs = json.loads((OUT / "source_inputs.json").read_text())
    candidates = {r["game_pk"]: r for r in inputs["weather_rows"] if r["season"] == 2026}
    keys = {}
    for row in candidates.values():
        key = NAMES[row["home_team"]], NAMES[row["away_team"]] + " vs " + NAMES[row["home_team"]], utc(row["start"])
        if key in keys:
            raise ValueError("Ambiguous same-time named game")
        keys[key] = row
    markets, missing_endpoints, hashes = {}, [], []
    records = list(RawStore().iter_records("kalshi_mlb_weather_discovery_v1"))
    for endpoint in ("/markets", "/historical/markets"):
        pages = {json.dumps(m["params"], sort_keys=True): (json.loads(p), m) for p, m in records if m.get("kind") == "markets" and m["url"].endswith(endpoint) and set(m["params"]) <= {"series_ticker", "limit", "cursor"}}
        cursor = ""
        for _ in range(40):
            params = {"series_ticker": "KXMLBGAME", "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            key = json.dumps(params, sort_keys=True)
            if key not in pages:
                missing_endpoints.append(endpoint)
                break
            doc, meta = pages[key]
            hashes.append(meta["sha256"])
            for market in doc["markets"]:
                markets[market["ticker"]] = market
            cursor = doc.get("cursor")
            if not cursor:
                break
        else:
            raise ValueError("Catalog page cap")
    if missing_endpoints:
        raise ValueError("Incomplete registered series traversal")
    admitted, excluded, observed = [], Counter(), set()
    for market in markets.values():
        parsed = parse_rule(market.get("rules_primary", ""))
        if parsed not in keys:
            continue
        row = keys[parsed]
        if market["market_type"] != "binary" or float(market.get("notional_value_dollars", 0)) != 1:
            excluded["nonunit_or_nonbinary"] += 1
            continue
        secondary = " ".join(market.get("rules_secondary", "").split())
        if "within two days" not in secondary or "fair price" not in secondary:
            excluded["unverified_exception_definition"] += 1
            continue
        if market.get("result") not in ("yes", "no") or float(market.get("settlement_value_dollars", -1)) not in (0, 1):
            excluded["exceptional_settlement_needs_model"] += 1
            continue
        payout = int(market["result"] == "yes")
        if payout != row["home_win"] or payout != float(market["settlement_value_dollars"]):
            raise ValueError("Mapped game outcome disagrees with market; do not discard a losing observation")
        if row["game_pk"] in observed:
            raise ValueError("Duplicate home contract for one original-start game")
        observed.add(row["game_pk"])
        admitted.append(dict(row, ticker=market["ticker"], event=market["event_ticker"], settlement_value=payout, open_time=market["open_time"], close_time=market["close_time"], settlement_ts=market["settlement_ts"]))
    result = {"complete": True, "catalog_contracts": len(markets), "candidate_games": len(candidates), "admitted": sorted(admitted, key=lambda r: r["start"]), "unmatched_candidate_games": sorted(set(candidates) - observed), "excluded": dict(excluded), "source_hashes": sorted(set(hashes)), "scope": "Exact original-start, named-home-team, observed binary-settlement subset. Retrospective schedules and exceptional/cancelled games limit generalization; no prices used."}
    (OUT / "contract_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"catalog": len(markets), "candidates": len(candidates), "admitted": len(admitted), "unmatched": len(result["unmatched_candidate_games"]), "excluded": dict(excluded)}))


if __name__ == "__main__":
    main()
