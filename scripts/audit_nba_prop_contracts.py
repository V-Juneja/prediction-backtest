"""Exact points, named-player and printed-tip mapping; preserve no-play payouts."""

import io
import json
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pdfplumber

from pp.data.store import RawStore
from scripts.audit_nba_injury_contracts import NAMES
from scripts.kalshi_nba_prop_model import OUT, point_boxes
from scripts.nba_injury_player_inputs import name_key

PATTERN = re.compile(r"If (.+?) records (\d+)\+ Points in the (.+?) (?:at|vs) (.+?) professional basketball game originally scheduled for ([A-Z][a-z]{2} \d{1,2}, 2026), then the market resolves to Yes\.")


def main():
    forecasts = json.loads((OUT / "forecasts.json").read_text())["forecasts"]
    names = json.loads((OUT / "player_selection.json").read_text())["players"]
    players = {name_key(r["name"]): r["athlete_id"] for r in names}
    keys = {(r["away"], r["home"], r["game_date"], r["player_id"]): r for r in forecasts}
    reports = {r["report_time"]: r for r in json.loads(open("reports/kalshi/nba_injury_v1/report_inputs.json").read())["reports"]}
    terms = list(RawStore().iter_records("kalshi_nba_props_terms_v1"))
    if len(terms) != 1:
        raise ValueError("One current terms document required")
    with pdfplumber.open(io.BytesIO(terms[0][0])) as pdf:
        term_text = " ".join(" ".join(p.extract_text() for p in pdf.pages).split())
    if "last fair price" not in term_text or "including all regulation quarters" not in term_text:
        raise ValueError("Unverified no-play/full-game definition")
    markets, hashes, queries = {}, [], []
    for payload, meta in RawStore().iter_records("kalshi_nba_props_catalog_v1"):
        doc = json.loads(payload)
        if doc.get("cursor"):
            raise ValueError("Unexhausted registered event query")
        hashes.append(meta["sha256"])
        queries.append((meta["url"], meta["params"]["event_ticker"]))
        markets.update({m["ticker"]: m for m in doc["markets"]})
    if len(queries) != 466 or len(set(queries)) != 466:
        raise ValueError("Frozen 233-game two-endpoint coverage changed")
    frame, _ = point_boxes()
    admitted, excluded = [], Counter()
    for market in markets.values():
        match = PATTERN.fullmatch(" ".join(market.get("rules_primary", "").split()))
        if not match or name_key(match[1]) not in players or match[3] not in NAMES or match[4] not in NAMES:
            continue
        player = players[name_key(match[1])]
        day = datetime.strptime(match[5], "%b %d, %Y").date().isoformat()
        key = NAMES[match[3]], NAMES[match[4]], day, player
        if key not in keys:
            excluded["no_eligible_fixed_player_forecast"] += 1
            continue
        forecast, threshold = keys[key], int(match[2])
        if not 1 <= threshold <= 200 or (market.get("floor_strike") is not None and abs(float(market["floor_strike"]) - (threshold - 0.5)) > 1e-8):
            raise ValueError("Threshold metadata conflicts with explicit inclusive point rule")
        if market["market_type"] != "binary" or float(market.get("notional_value_dollars", 0)) != 1:
            excluded["nonunit_or_nonbinary"] += 1
            continue
        secondary = " ".join(market.get("rules_secondary", "").split()).lower()
        if "never takes the court" not in secondary or "fair market price" not in secondary:
            excluded["unverified_no_play_rule"] += 1
            continue
        report = reports[forecast["report_time"]]
        clocks = {r["game_time_text"] for r in report["teams"] if r["game_date"] == day and r["matchup"] == forecast["matchup"]}
        if len(clocks) != 1:
            excluded["missing_or_conflicting_printed_tip"] += 1
            continue
        clock = next(iter(clocks))
        hour, minute = map(int, clock.replace("(ET)", "").split(":"))
        available = pd.Timestamp(forecast["assumed_report_available"])
        interpretations = [pd.Timestamp(datetime.fromisoformat(day).replace(hour=hour % 12 + offset, minute=minute, tzinfo=ZoneInfo("America/New_York"))) for offset in (0, 12)]
        future = [t for t in interpretations if t > available]
        if len(future) != 1 or future[0] != pd.Timestamp(forecast["start"]):
            excluded["unverified_official_tip"] += 1
            continue
        try:
            payout = float(market["settlement_value_dollars"])
        except (KeyError, TypeError, ValueError):
            excluded["missing_settlement_fraction"] += 1
            continue
        if not 0 <= payout <= 1 or not market.get("settlement_ts"):
            raise ValueError("Unbounded or unfinished settlement")
        actual = frame[(frame.game_id == forecast["game_id"]) & (frame.athlete_id == player)]
        known_points = len(actual) == 1 and pd.notna(actual.points.iloc[0])
        entered = len(actual) == 1 and (actual.minutes.iloc[0] > 0 or actual.points.iloc[0] > 0 or bool(actual.starter.eq(True).iloc[0]))
        if entered and known_points and payout != int(actual.points.iloc[0] >= threshold):
            raise ValueError("Entered player's observed settlement conflicts with points; do not discard losing data")
        admitted.append({k: forecast[k] for k in ("game_id", "game_date", "away", "home", "start", "decision", "player_id", "club")} | {"ticker": market["ticker"], "event": market["event_ticker"], "threshold": threshold, "settlement_value": payout, "entered_observed": bool(entered), "actual_points": float(actual.points.iloc[0]) if known_points else None, "open_time": market["open_time"], "close_time": market["close_time"], "settlement_ts": market["settlement_ts"], "printed_game_clock": clock})
    output = {"complete": True, "catalog_contracts": len(markets), "admitted": sorted(admitted, key=lambda r: r["ticker"]), "games": len({r["game_id"] for r in admitted}), "player_games": len({(r["game_id"], r["player_id"]) for r in admitted}), "excluded": dict(excluded), "source_sha256": hashes, "terms_sha256": terms[0][1]["sha256"], "scope": "Observed settlement fractions retained for no-play/uncertain-entry cases; no retrospective participation filter. Current terms are not authenticated January rule versions."}
    (OUT / "contract_audit.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({k: v for k, v in output.items() if k not in ("admitted", "source_sha256", "terms_sha256")}))


if __name__ == "__main__":
    main()
