"""Original #43 payroll consensus empirical-error replay."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_payroll_consensus import OUT, catalog
from scripts.collect_payroll_consensus_candles import SOURCE
from scripts.extract_payroll_consensus import SPEC
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_hourly_quote_inputs import load
from scripts.kalshi_payroll_consensus_model import probability


def replay(events, markets, quotes, forecasts, spec):
    parameters = {(r["target"], r["model"]): r for r in forecasts}
    orders, predictions = defaultdict(list), []
    diagnostics = defaultdict(int)
    for event in events:
        times = sorted(
            {
                ts
                for c in event["contracts"]
                for ts in quotes.get(c["ticker"], {})
                if event["decision"] + 3600 <= ts <= event["decision"] + 6 * 3600
            }
        )
        if not times:
            diagnostics["no_entry_quotes"] += 1
            continue
        entry = times[0]
        for model in spec["models"]:
            forecast = parameters.get((event["target"], model))
            if forecast is None:
                diagnostics[model + ":unavailable_forecast_history"] += 1
                continue
            if forecast["decision"] != event["decision"]:
                raise ValueError("Forecast decision mismatch")
            center, errors = forecast["center"], forecast["errors"]
            options = []
            for c in event["contracts"]:
                ticker = c["ticker"]
                if entry not in quotes.get(ticker, {}):
                    continue
                bid, ask = quotes[ticker][entry]
                p = probability(center, errors, float(c["threshold_jobs"]))
                predictions.append(
                    {
                        "model": model,
                        "event": event["event"],
                        "target": event["target"],
                        "ticker": ticker,
                        "decision": event["decision"],
                        "entry": entry,
                        "p": p,
                        "center": center,
                        "error_count": len(errors),
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[ticker]["result"] == "yes"),
                        "source_vintages": {"calendar_sha256": forecast["calendar_sha256"]},
                        "calibration_targets": forecast["training_targets"],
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
    spec = dict(
        json.loads(SPEC.read_text()),
        bankroll=10000,
        event_cash_cap=100,
        max_contracts=100,
        minimum_net_edge=0.05,
        slippage_per_entry=[0, 0.01, 0.02],
    )
    audit_path, parameters_path = OUT / "input_audit.json", OUT / "forecasts.json"
    audit = json.loads(audit_path.read_text())
    forecasts = json.loads(parameters_path.read_text())["forecasts"]
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != audit["admitted_contracts"]:
        raise ValueError("Incomplete payroll revision collection")
    if collection["input_audit_sha256"] != hashlib.sha256(audit_path.read_bytes()).hexdigest():
        raise ValueError("payroll revision quote cohort changed")
    markets, hashes = catalog()
    quotes, qhashes, quality = load(SOURCE, markets)
    orders, predictions, diagnostics = replay(audit["events"], markets, quotes, forecasts, spec)
    later = {e["event"] for e in audit["events"][int(0.7 * len(audit["events"])) :]}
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
    files = [
        SPEC,
        audit_path,
        parameters_path,
        Path(__file__),
        Path("scripts/kalshi_payroll_consensus_model.py"),
        Path("scripts/extract_payroll_consensus.py"),
        Path("scripts/audit_payroll_consensus.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
        Path("data/derived/payroll_consensus_v1/inputs.json"),
        Path("data/derived/payroll_consensus_v1/terms_text.json"),
    ]
    manifest = {
        "original_ids": [43],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "events": len(audit["events"]),
        "contracts": audit["admitted_contracts"],
        "later_event_ids": sorted(later),
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(
            set(
                hashes
                + qhashes
                + [
                    m["sha256"]
                    for source in (
                        "alfred_payroll_revision_v1",
                        "payroll_consensus_discovery_v1",
                        "kalshi_payroll_consensus_terms_v1",
                    )
                    for _, m in RawStore().iter_records(source)
                ]
            )
        ),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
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
