"""Replay frozen remaining-games forecasts against first eligible quote times."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_nba_series_inputs import GAMES, OUT, SPEC, prepare
from scripts.kalshi_nba_series_model import distribution, payoff

CANDLES = "kalshi_nba_series_candles_v1"


def terminal_probabilities(event, state, model, spec):
    if model == "fair_games_control":
        probabilities = [0.5] * 7
    else:
        if model not in ("updated_elo", "frozen_preseries_elo"):
            raise ValueError("Unknown series model")
        a, b = state["updated_ratings" if model == "updated_elo" else "frozen_ratings"]
        host_a = state["first_home_team"] == event["teams"][0]
        probabilities = []
        for game in range(7):
            a_home = host_a == (game in (0, 1, 4, 6))
            advantage = spec["elo"]["home_advantage"] * (1 if a_home else -1)
            probabilities.append(1 / (1 + 10 ** (-(a - b + advantage) / spec["elo"]["scale"])))
    return distribution(probabilities, *state["wins"])


def quotes_from_raw(markets):
    quotes, hashes = defaultdict(dict), []
    invalid = defaultdict(int)
    for payload, meta in RawStore().iter_records(CANDLES):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = int(bar["end_period_ts"])
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and volume > 0
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                    and meta["params"]["start_ts"] <= ts <= meta["params"]["end_ts"]
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                if ts in quotes[ticker] and quotes[ticker][ts] != (bid, ask):
                    raise RuntimeError("Conflicting quotes")
                quotes[ticker][ts] = bid, ask
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)


def replay(events, markets, quotes, spec):
    orders, predictions = defaultdict(list), []
    diagnostics = defaultdict(int)
    for event in events:
        for state in event["decisions"]:
            decision = state["decision"]
            times = sorted(
                {
                    ts
                    for c in event["contracts"]
                    for ts in quotes.get(c["ticker"], {})
                    if decision + 3600 <= ts <= decision + 86400
                }
            )
            if not times:
                diagnostics["no_entry_quote"] += 1
                continue
            entry = times[0]
            for model in spec["models"]:
                terminal = terminal_probabilities(event, state, model, spec)
                options = []
                for contract in event["contracts"]:
                    ticker = contract["ticker"]
                    if entry not in quotes.get(ticker, {}):
                        continue
                    bid, ask = quotes[ticker][entry]
                    p = min(
                        1.0,
                        max(
                            0.0,
                            sum(prob * payoff(contract, score) for score, prob in terminal.items()),
                        ),
                    )
                    predictions.append(
                        {
                            "model": model,
                            "event": event["event"],
                            "season": event["season"],
                            "ticker": ticker,
                            "decision": decision,
                            "entry": entry,
                            "phase": state["phase"],
                            "wins": state["wins"],
                            "p": p,
                            "bid": bid,
                            "ask": ask,
                            "outcome": int(markets[ticker]["result"] == "yes"),
                        }
                    )
                    for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                        edge = winp - price - fee(price)
                        if edge >= spec["minimum_net_edge"]:
                            options.append((edge, ticker, side, price, winp))
                if options:
                    _, ticker, side, price, winp = max(options)
                    orders[model].append(
                        Order(
                            model,
                            event["event"],
                            entry,
                            timestamp(markets[ticker]["settlement_ts"]),
                            (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                            forecast_win_probability=winp,
                        )
                    )
    return orders, predictions, dict(diagnostics)


def main():
    spec = json.loads(SPEC.read_text())
    events, markets, rejected = prepare()
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != sum(
        len(e["contracts"]) for e in events
    ):
        raise ValueError("Incomplete NBA series collection")
    if (
        collection["decision_inputs_sha256"]
        != hashlib.sha256((OUT / "decision_inputs.json").read_bytes()).hexdigest()
    ):
        raise ValueError("Collection decisions changed")
    quotes, qhashes, quality = quotes_from_raw(markets)
    orders, predictions, diagnostics = replay(events, markets, quotes, spec)
    later = {e["event"] for e in events if e["season"] == 2026}
    results, trades = [], []
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[model] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in spec["slippage_per_entry"]:
                stats, rows = simulate(selected, slippage=slip)
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "original_ids": [69],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "series": len(events),
        "contracts": sum(len(e["contracts"]) for e in events),
        "decisions": sum(len(e["decisions"]) for e in events),
        "rejected": rejected,
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "later_event_ids": sorted(later),
        "input_sha256": sorted(
            set(
                qhashes
                + [m["sha256"] for _, m in RawStore().iter_records("kalshi_nba_series_catalog_v1")]
            )
        ),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                GAMES,
                SPEC,
                OUT / "decision_inputs.json",
                OUT / "contract_audit.json",
                Path("scripts/kalshi_nba_series_inputs.py"),
                Path("scripts/kalshi_nba_series_model.py"),
                Path("scripts/kalshi_nba_series_replay.py"),
            )
        },
    }
    for name, value in [
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
        ("manifest", manifest),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
