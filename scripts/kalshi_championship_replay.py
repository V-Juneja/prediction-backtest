"""Replay fixed title forecasts at first eligible delayed quote timestamps."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_championship_inputs import OUT, SPEC
from scripts.collect_championship_candles import SOURCE
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_winner_qualification import catalog


def quotes_from_raw(markets):
    quotes, hashes = defaultdict(dict), []
    invalid = defaultdict(int)
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker, m = meta["ticker"], markets[meta["ticker"]]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = int(bar["end_period_ts"])
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.050000001
                    and volume > 0
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                    and meta["params"]["start_ts"] <= ts <= meta["params"]["end_ts"]
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                if ts in quotes[ticker] and quotes[ticker][ts] != (bid, ask):
                    raise RuntimeError("Conflicting title quote")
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
                options = []
                for c in event["contracts"]:
                    ticker = c["ticker"]
                    if entry not in quotes.get(ticker, {}):
                        continue
                    bid, ask = quotes[ticker][entry]
                    p = min(1.0, max(0.0, state["probabilities"][model][c["team"]]))
                    predictions.append(
                        {
                            "model": model,
                            "event": event["event"],
                            "season": event["season"],
                            "ticker": ticker,
                            "team": c["team"],
                            "decision": decision,
                            "entry": entry,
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
    inputs = json.loads((OUT / "decision_inputs.json").read_text())
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != sum(
        len(e["contracts"]) for e in inputs["events"]
    ):
        raise ValueError("Incomplete title collection")
    if (
        collection["decision_inputs_sha256"]
        != hashlib.sha256((OUT / "decision_inputs.json").read_bytes()).hexdigest()
    ):
        raise ValueError("Title decisions changed after collection")
    spec = json.loads(SPEC.read_text())
    markets, hashes = catalog()
    quotes, qhashes, quality = quotes_from_raw(markets)
    orders, predictions, diagnostics = replay(inputs["events"], markets, quotes, spec)
    later = {e["event"] for e in inputs["events"] if e["season"] == 2026}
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
    paths = [
        SPEC,
        OUT / "decision_inputs.json",
        OUT / "input_audit.json",
        Path("scripts/kalshi_championship_model.py"),
        Path("scripts/kalshi_championship_inputs.py"),
        Path("scripts/kalshi_championship_replay.py"),
        Path("scripts/kalshi_nba_series_inputs.py"),
    ]
    manifest = {
        "original_ids": [65],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "seasons": len(inputs["events"]),
        "contracts": collection["contracts"],
        "decisions": sum(len(e["decisions"]) for e in inputs["events"]),
        "later_event_ids": sorted(later),
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(set(hashes + qhashes)),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
        },
    }
    for name, value in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
