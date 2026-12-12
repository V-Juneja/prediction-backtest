"""Original #94: resolved-prior price calibration conditioned on expiry horizon."""

import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import load, timestamp

OUT = Path("reports/kalshi/expiry_calibration_v1")
SPEC = Path("experiments/specs/expiry_calibration_v1.json")


def snapshots(markets, quotes, horizons):
    records = []
    missing = defaultdict(int)
    for ticker, m in sorted(markets.items()):
        closed = timestamp(m.get("close_time"))
        if closed is None:
            missing["missing_close"] += 1
            continue
        for horizon in horizons:
            decision = math.ceil((closed - horizon * 3600) / 3600) * 3600
            q = quotes[ticker].get(decision)
            if q is None:
                missing["missing_decision_quote"] += 1
                continue
            records.append(
                {
                    "ticker": ticker,
                    "event": m.get("event_ticker") or ticker,
                    "series": ticker.split("-")[0],
                    "horizon": horizon,
                    "decision": decision,
                    "entry": decision + 3600,
                    "p": (q[0] + q[1]) / 2,
                    "y": int(m["result"] == "yes"),
                    "resolved": timestamp(m["settlement_ts"]),
                }
            )
    return sorted(
        records, key=lambda r: (r["decision"], r["event"], r["ticker"], r["horizon"])
    ), dict(missing)


def estimate(row, history, model, spec):
    cell = min(spec["probability_bins"] - 1, int(row["p"] * spec["probability_bins"]))
    # Different horizons of the same contract share an outcome. Collapse all
    # applicable residuals to one event contribution before averaging.
    groups = defaultdict(list)
    for old in history:
        if (
            old["series"] != row["series"]
            or old["event"] == row["event"]
            or old["resolved"] >= row["decision"]
            or old["decision"] >= row["decision"]
        ):
            continue
        if model == "expiry_price_cell" and old["horizon"] != row["horizon"]:
            continue
        if min(spec["probability_bins"] - 1, int(old["p"] * spec["probability_bins"])) != cell:
            continue
        groups[old["event"]].append(old["y"] - old["p"])
    if len(groups) < spec["minimum_cell_events"]:
        return None
    bias = sum(float(np.mean(values)) for values in groups.values()) / (
        len(groups) + spec["shrinkage_event_count"]
    )
    return float(np.clip(row["p"] + bias, 0, 1)), len(groups)


def replay(markets, quotes, spec):
    records, diagnostics = snapshots(
        markets, quotes, spec["decision_horizons_hours_before_recorded_close"]
    )
    diagnostics = defaultdict(int, diagnostics)
    predictions = []
    options = defaultdict(list)
    for row in records:
        entryquote = quotes[row["ticker"]].get(row["entry"])
        for model in spec["models"]:
            result = estimate(row, records, model, spec)
            if result is None:
                diagnostics[model + ":insufficient_training"] += 1
                continue
            p, n = result
            predictions.append(
                dict(
                    row,
                    model=model,
                    estimated_p=p,
                    training_events=n,
                    entry_quote_available=entryquote is not None,
                )
            )
            if entryquote is None:
                diagnostics[model + ":missing_entry_quote"] += 1
                continue
            m = markets[row["ticker"]]
            if row["entry"] >= timestamp(m["close_time"]):
                diagnostics[model + ":entry_after_close"] += 1
                continue
            bid, ask, _ = entryquote
            for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                edge = winp - price - fee(price)
                if edge >= spec["minimum_net_edge"]:
                    name = f"{model}:h{row['horizon']}:{row['series']}"
                    options[(name, row["event"])].append(
                        (edge, row["ticker"], side, price, winp, row)
                    )
    orders = defaultdict(list)
    for (name, event), choices in sorted(options.items()):
        # Multiple event contracts can have different recorded closing times.
        # Commit at the earliest eligible entry, never choose a later quote
        # based on its ultimate profitability or better estimated edge.
        first = min(choice[-1]["entry"] for choice in choices)
        _, ticker, side, price, winp, row = max(
            (c for c in choices if c[-1]["entry"] == first), key=lambda c: (c[0], c[1], c[2])
        )
        orders[name].append(
            Order(
                name,
                event,
                row["entry"],
                row["resolved"],
                (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                forecast_win_probability=winp,
            )
        )
    return orders, predictions, dict(diagnostics)


def main():
    spec = json.loads(SPEC.read_text())
    markets, quotes, quality, hashes = load()
    orders, predictions, diagnostics = replay(markets, quotes, spec)
    event_first = {}
    for ticker, m in markets.items():
        event = m.get("event_ticker") or ticker
        event_first[event] = min(event_first.get(event, math.inf), min(quotes[ticker]))
    events = sorted(event_first, key=lambda event: (event_first[event], event))
    later = set(events[int(0.7 * len(events)) :])
    results, trades = [], []
    for series in sorted({t.split("-")[0] for t in markets}):
        for horizon in spec["decision_horizons_hours_before_recorded_close"]:
            for model in spec["models"]:
                name = f"{model}:h{horizon}:{series}"
                for split in ("development", "later_evaluation"):
                    selected = [
                        o
                        for o in orders[name]
                        if (o.event in later) == (split == "later_evaluation")
                    ]
                    for slip in spec["slippage_per_entry"]:
                        stats, rows = simulate(selected, slippage=slip)
                        stats.update(model=name, split=split, slippage=slip)
                        results.append(stats)
                        if slip == 0:
                            trades.extend(dict(row, split=split) for row in rows)
    manifest = {
        "original_ids": [94],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "input_sha256": hashes,
        "quote_quality": quality,
        "diagnostics": diagnostics,
        "later_event_ids": sorted(later),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            [
                r
                for r in results
                if r["split"] == "later_evaluation" and r["slippage"] == 0 and r["trades"]
            ],
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
