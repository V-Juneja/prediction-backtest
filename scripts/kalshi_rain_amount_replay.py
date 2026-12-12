"""Exact-time amount-threshold replay with matched categorical/PoP controls."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_rain_amount_inputs import OUT, prepare
from scripts.collect_rain_amount_candles import SOURCE
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_rain_amount_model import SPEC, estimate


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
                    raise RuntimeError("Conflicting amount quote")
                quotes[ticker][ts] = bid, ask
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)


def replay(days, markets, quotes, spec):
    targets = [d for d in days if d["contracts"]]
    orders, predictions = defaultdict(list), []
    diagnostics = defaultdict(int)
    for day in targets:
        entry = day["decision"] + 3600
        available = [c for c in day["contracts"] if entry in quotes.get(c["ticker"], {})]
        if not available:
            diagnostics["no_exact_entry_quote"] += 1
            continue
        for model in spec["models"]:
            options = []
            for c in available:
                parameters = estimate(day, days, c["threshold"], model, spec)
                if parameters is None:
                    diagnostics[model + ":insufficient_history_or_features"] += 1
                    continue
                p, training_dates = parameters
                ticker = c["ticker"]
                bid, ask = quotes[ticker][entry]
                event = "NYC-RAIN-AMOUNT:" + day["target"]
                predictions.append(
                    {
                        "model": model,
                        "event": event,
                        "target": day["target"],
                        "ticker": ticker,
                        "decision": day["decision"],
                        "entry": entry,
                        "threshold": c["threshold"],
                        "p": p,
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[ticker]["result"] == "yes"),
                        "selected_training_dates": training_dates,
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
                        "NYC-RAIN-AMOUNT:" + day["target"],
                        entry,
                        timestamp(markets[ticker]["settlement_ts"]),
                        (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                        forecast_win_probability=winp,
                    )
                )
    return orders, predictions, dict(diagnostics)


def main():
    spec = json.loads(SPEC.read_text())
    markets, _, _, hashes = prepare()
    features_path = OUT / "forecast_features.json"
    days = json.loads(features_path.read_text())["days"]
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != sum(
        len(d["contracts"]) for d in days
    ):
        raise ValueError("Incomplete amount collection")
    if (
        collection["input_audit_sha256"]
        != hashlib.sha256((OUT / "input_audit.json").read_bytes()).hexdigest()
    ):
        raise ValueError("Audited quote cohort changed")
    quotes, qhashes, quality = quotes_from_raw(markets)
    orders, predictions, diagnostics = replay(days, markets, quotes, spec)
    targets = [d for d in days if d["contracts"]]
    later_dates = {d["target"] for d in targets[int(0.7 * len(targets)) :]}
    later = {"NYC-RAIN-AMOUNT:" + date for date in later_dates}
    results, trades = [], []
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[model] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in spec["slippage_per_entry"]:
                stats, rows = simulate(
                    selected,
                    bankroll=spec["bankroll"],
                    event_cap=spec["event_cash_cap"],
                    contracts=spec["max_contracts"],
                    slippage=slip,
                )
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    source_hashes = [m["sha256"] for _, m in RawStore().iter_records("iem_rain_amount_v1")]
    manifest = {
        "original_ids": [33],
        "scope": spec["scope"],
        "trading_evaluation_status": "not_testable_no_eligible_entry_quotes"
        if not predictions
        else "scoped_historical_replay",
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "target_days": len(targets),
        "contracts": collection["contracts"],
        "training_label_days": len(days),
        "later_event_ids": sorted(later),
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(set(hashes + qhashes + source_hashes)),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                SPEC,
                features_path,
                OUT / "input_audit.json",
                Path(__file__),
                Path("scripts/kalshi_rain_amount_model.py"),
                Path("scripts/audit_rain_amount_inputs.py"),
            )
        },
    }
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
