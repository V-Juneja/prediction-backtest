"""Named original-date contracts with independently printed pregame clock checks."""

import io
import json
import re
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pdfplumber

from pp.data.store import RawStore
from scripts.extract_nba_injury_reports import OUT
from scripts.nba_injury_player_inputs import boxes

NAMES = dict(zip(["Atlanta", "Boston", "Brooklyn", "Charlotte", "Chicago", "Cleveland", "Dallas", "Denver", "Detroit", "Golden State", "Houston", "Indiana", "Los Angeles C", "Los Angeles L", "Memphis", "Miami", "Milwaukee", "Minnesota", "New Orleans", "New York", "Oklahoma City", "Orlando", "Philadelphia", "Phoenix", "Portland", "Sacramento", "San Antonio", "Toronto", "Utah", "Washington"], ["ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GSW", "HOU", "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NOP", "NYK", "OKC", "ORL", "PHI", "PHX", "POR", "SAC", "SAS", "TOR", "UTA", "WAS"]))
NAMES["New York K"] = "NYK"
PATTERN = re.compile(r"If (.+?) wins the (.+?) (?:at|vs) (.+?) professional basketball game originally scheduled for ([A-Z][a-z]{2} \d{1,2}, 2026), then the market resolves to Yes\.")


def main():
    fitted = json.loads((OUT / "forecasts.json").read_text())
    forecasts = {r["game_id"]: r for r in fitted["forecasts"]}
    candidates = json.loads((OUT / "player_input_audit.json").read_text())["matched_transitions"]
    terms = list(RawStore().iter_records("kalshi_nba_injury_terms_v1"))
    if len(terms) != 1:
        raise ValueError("One immutable current terms document required")
    with pdfplumber.open(io.BytesIO(terms[0][0])) as pdf:
        text = " ".join(" ".join(p.extract_text() for p in pdf.pages).split())
    if "regulation time and any officially designated overtime periods" not in text:
        raise ValueError("Unverified default overtime definition")
    markets, hashes, terminal = {}, [], set()
    for payload, meta in RawStore().iter_records("kalshi_nba_injury_catalog_v1"):
        doc = json.loads(payload)
        hashes.append(meta["sha256"])
        if not doc.get("cursor"):
            terminal.add(meta["url"].split("/trade-api/v2")[-1])
        markets.update({m["ticker"]: m for m in doc["markets"]})
    if terminal != {"/markets", "/historical/markets"}:
        raise ValueError("Both catalog traversals must exhaust")
    keys = {(r["away"], r["home"], r["game_date"]): r for r in forecasts.values()}
    if len(keys) != len(forecasts):
        raise ValueError("Ambiguous same-date game")
    frame, _ = boxes()
    admitted, excluded, seen = [], Counter(), set()
    for market in markets.values():
        match = PATTERN.fullmatch(" ".join(market.get("rules_primary", "").split()))
        if not match or any(name not in NAMES for name in match.groups()[:3]):
            continue
        winner, away, home = [NAMES[name] for name in match.groups()[:3]]
        day = datetime.strptime(match[4], "%b %d, %Y").date().isoformat()
        if winner != home or (away, home, day) not in keys:
            continue
        forecast = keys[away, home, day]
        game_id, decision = forecast["game_id"], pd.Timestamp(forecast["decision"])
        trigger = next(c for c in candidates if c["game_id"] == game_id and pd.Timestamp(c["assumed_available"]) == decision)
        hour, minute = map(int, trigger["game_time_text"].replace("(ET)", "").split(":"))
        clocks = [pd.Timestamp(datetime.fromisoformat(day).replace(hour=hour % 12 + offset, minute=minute, tzinfo=ZoneInfo("America/New_York"))) for offset in (0, 12)]
        possible = [clock for clock in clocks if clock > decision + pd.Timedelta(hours=1)]
        if len(possible) != 1 or possible[0] != pd.Timestamp(forecast["start"]):
            excluded["unverified_official_pregame_clock"] += 1
            continue
        if market["market_type"] != "binary" or float(market.get("notional_value_dollars", 0)) != 1:
            excluded["nonunit_or_nonbinary"] += 1
            continue
        if market.get("result") not in ("yes", "no") or float(market.get("settlement_value_dollars", -1)) not in (0, 1):
            excluded["exceptional_settlement_needs_model"] += 1
            continue
        game = frame[frame.game_id == game_id]
        actual = int(game[game.home_away == "home"].team_score.iloc[0] > game[game.home_away == "away"].team_score.iloc[0])
        if actual != int(market["result"] == "yes") or actual != float(market["settlement_value_dollars"]):
            raise ValueError("Mapped outcome conflicts; do not silently drop a losing game")
        if game_id in seen:
            raise ValueError("Duplicate home contract")
        seen.add(game_id)
        admitted.append({k: forecast[k] for k in ("game_id", "game_date", "home", "away", "start", "decision", "report_day")} | {"ticker": market["ticker"], "event": market["event_ticker"], "settlement_value": actual, "open_time": market["open_time"], "close_time": market["close_time"], "settlement_ts": market["settlement_ts"], "printed_game_clock": trigger["game_time_text"]})
    output = {"complete": True, "catalog_contracts": len(markets), "forecast_games": len(forecasts), "admitted": sorted(admitted, key=lambda r: r["decision"]), "unmatched_forecast_game_ids": sorted(set(forecasts) - seen), "excluded": dict(excluded), "source_sha256": hashes, "current_terms_sha256": terms[0][1]["sha256"], "original_rule_vintage_certified": False, "scope": "Named-date full-game normal binary subset; printed official PDF clocks support pregame timing. Current terms are not authenticated January rule versions; cancellation/fair-price risk remains unmodeled."}
    (OUT / "contract_audit.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"forecast_games": len(forecasts), "admitted": len(admitted), "unmatched": len(output["unmatched_forecast_game_ids"]), "excluded": dict(excluded)}))


if __name__ == "__main__":
    main()
