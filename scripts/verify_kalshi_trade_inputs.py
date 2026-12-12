"""Stdlib audit of exported legs against raw entry/exit quotes and settlements.

Checks observed candle prices, not executable size, original receipt times or
historical rule versions. Supports the baseline generic fee model only.
"""

import gzip
import hashlib
import json
import sqlite3
from collections import defaultdict
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from pathlib import Path

from scripts.verify_kalshi_replays import FOLDERS

SOURCES = (
    "kalshi",
    "kalshi_sports_extension",
    "kalshi_nba_replication",
    "kalshi_strategy_extension",
    "kalshi_low_nyc",
    "kalshi_low_nyc_all_brackets",
    "kalshi_duplicate_payoff",
    "weather_replication_2026_oct_dec",
    "kalshi_economics_research_v1",
    "kalshi_unemployment_candles_v1",
    "kalshi_gdpnow_candles_v1",
    "kalshi_spf_dispersion_candles_v1",
    "kalshi_cpi_yoy_catalog_v1",
    "kalshi_cpi_base_candles_v1",
    "kalshi_unresolved_catalog_v1",
    "kalshi_ppi_candles_v2",
    "kalshi_payroll_revisions_catalog_v1",
    "kalshi_payroll_revision_candles_v1",
    "kalshi_payroll_consensus_catalog_v1",
    "kalshi_payroll_consensus_candles_v1",
    "kalshi_presidential_catalog_v1",
    "kalshi_poll_candles_v1",
    "kalshi_joint_election_catalog_v1",
    "kalshi_joint_poll_candles_v1",
    "kalshi_nba_series_catalog_v1",
    "kalshi_nba_series_candles_v1",
    "kalshi_series_union_candles_v1",
    "kalshi_championship_candles_v1",
    "kalshi_tournament_candles_v1",
    "kalshi_mlb_weather_discovery_v1",
    "kalshi_mlb_weather_candles_v1",
    "kalshi_nba_injury_catalog_v1",
    "kalshi_nba_injury_candles_v1",
    "kalshi_nba_props_catalog_v1",
    "kalshi_nba_prop_candles_v1",
    "kalshi_rain_amount_catalog_v1",
    "kalshi_rain_amount_candles_v1",
    "kalshi_claims_candles_v1",
    "kalshi_rain_catalog_v1",
    "kalshi_rain_candles_v1",
    "kalshi_range_replication_minute_v2",
    "kalshi_implication_catalog_v1",
    "kalshi_winner_qualification_candles_v1",
)


def price(value):
    try:
        result = Decimal(str(value)).quantize(Decimal(".0001"))
    except InvalidOperation as exc:
        raise ValueError("Invalid binary price") from exc
    if not result.is_finite() or not 0 <= result <= 1:
        raise ValueError("Invalid binary price")
    return result


def taker_fee(p, units):
    return (Decimal(".07") * Decimal(units) * p * (1 - p)).quantize(
        Decimal(".01"), rounding=ROUND_CEILING
    )


def raw_inputs():
    markets = {}
    quotes = defaultdict(set)
    for source in SOURCES:
        for path in sorted((Path("data/raw") / source).glob("*/*.json.gz")):
            meta = json.loads(path.with_suffix("").with_suffix(".meta.json").read_text())
            payload = gzip.decompress(path.read_bytes())
            if hashlib.sha256(payload).hexdigest() != meta["sha256"]:
                raise ValueError("Raw hash mismatch")
            if meta.get("http_status", 200) != 200 or meta.get("kind") in (
                "observations",
                "forecast",
                "cutoff",
            ):
                continue
            doc = json.loads(payload)
            if meta["url"].endswith("/markets"):
                for m in doc.get("markets", []):
                    markets[m["ticker"]] = m
            elif "/candlesticks" in meta["url"] and meta["params"].get("period_interval") in (1, 60):
                ticker = doc.get("ticker") or meta.get("ticker")
                for bar in doc.get("candlesticks", []):
                    try:
                        bid = price(
                            bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close"))
                        )
                        ask = price(
                            bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close"))
                        )
                    except (KeyError, TypeError, ValueError):
                        continue
                    quotes[(ticker, bar["end_period_ts"])].add((bid, ask))
    # Duplicate diagnostic metadata resides in the verified compact pointer index.
    selected = Path("reports/kalshi/duplicate_payoff_replay_v1/selected_pairs.json")
    if selected.exists():
        db = sqlite3.connect("file:data/kalshi_compact/catalog.sqlite?mode=ro", uri=True)
        for _, a, b, _, _ in json.loads(selected.read_text()):
            for ticker in (a, b):
                row = db.execute(
                    "SELECT p.path,m.row_index,m.page_hash FROM markets m JOIN pages p ON m.page_hash=p.hash WHERE m.ticker=?",
                    (ticker,),
                ).fetchone()
                if row is None:
                    raise ValueError("Missing compact metadata")
                payload = gzip.decompress(Path(row[0]).read_bytes())
                if hashlib.sha256(payload).hexdigest() != row[2]:
                    raise ValueError("Compact hash mismatch")
                m = json.loads(payload)["markets"][row[1]]
                if m["ticker"] != ticker:
                    raise ValueError("Compact pointer mismatch")
                markets[ticker] = m
        db.close()
    return markets, quotes


def main():
    markets, quotes = raw_inputs()
    results = []
    for folder in FOLDERS:
        path = Path("reports/kalshi") / folder / "trades.json"
        rows = json.loads(path.read_text())
        checked = 0
        for row in rows:
            if "legs_detail" not in row:
                raise ValueError(f"Legacy log lacks verifiable legs: {folder}; rerun")
            n = row["contracts"]
            total_cost = Decimal(0)
            total_exit = Decimal(0)
            for leg in row["legs_detail"]:
                ticker = leg["ticker"]
                side = leg["side"]
                entry = price(leg["entry_price"])
                exit_value = price(leg["unit_exit_value"])
                available = quotes.get((ticker, row["entered"]), set())
                entry_prices = {ask if side == "yes" else 1 - bid for bid, ask in available}
                if entry not in entry_prices:
                    raise ValueError(f"Entry quote mismatch: {folder} {ticker}")
                m = markets[ticker]
                from datetime import datetime

                close = int(datetime.fromisoformat(m["close_time"]).timestamp())
                settled = int(datetime.fromisoformat(m["settlement_ts"]).timestamp())
                if not row["entered"] < min(close, settled):
                    raise ValueError("Entry after trading/settlement")
                total_cost += n * entry + taker_fee(entry, n)
                if row["exit_is_trade"]:
                    available = quotes.get((ticker, row["exited"]), set())
                    exit_prices = {bid if side == "yes" else 1 - ask for bid, ask in available}
                    if exit_value not in exit_prices:
                        raise ValueError("Exit quote mismatch")
                    total_exit += n * exit_value - taker_fee(exit_value, n)
                else:
                    if row["exited"] < settled:
                        raise ValueError("Settlement cash released early")
                    yes_value = (
                        Decimal(m["settlement_value_dollars"])
                        if m.get("settlement_value_dollars") is not None
                        else Decimal(int(m["result"] == "yes"))
                    )
                    expected = yes_value if side == "yes" else 1 - yes_value
                    if exit_value != expected:
                        raise ValueError("Wrong outcome/side payout")
                    total_exit += n * exit_value
            if abs(float(total_cost) - row["cost"]) > 1e-6:
                raise ValueError(f"Entry cost/fee mismatch: {folder}")
            if abs(float(total_exit) - row["payout"]) > 1e-6:
                raise ValueError(f"Exit/settlement mismatch: {folder}")
            checked += 1
        results.append({"folder": folder, "trade_rows_checked": checked, "status": "passed"})
    out = Path("reports/kalshi/evidence_suite_v1/trade_input_verification.json")
    out.write_text(
        json.dumps(
            {
                "scope": "Raw candle-price, generic-fee and settlement-side audit; no actual-fill proof",
                "results": results,
            },
            indent=2,
        )
    )
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
