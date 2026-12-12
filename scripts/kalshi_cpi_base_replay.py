"""Original #49 fixed-time YoY inflation test from dated index-base forecasts."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from scipy.stats import norm

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_cpi_base_effects import OUT, catalog
from scripts.collect_cpi_base_candles import SOURCE
from scripts.kalshi_cpi_base_model import SPEC
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_hourly_quote_inputs import load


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
                if event["decision"] + 3600 <= ts <= event["decision"] + 7 * 86400
            }
        )
        if not times:
            diagnostics["no_entry_quotes"] += 1
            continue
        entry = times[0]
        for model in spec["models"]:
            forecast = parameters.get((event["target"], model))
            if forecast is None or forecast["calibrated"] is None:
                diagnostics[model + ":unavailable_forecast_history"] += 1
                continue
            if forecast["decision"] != event["decision"]:
                raise ValueError("Forecast decision mismatch")
            mean, sigma = forecast["calibrated"]["mean"], forecast["calibrated"]["sigma"]
            options = []
            for c in event["contracts"]:
                ticker = c["ticker"]
                if entry not in quotes.get(ticker, {}):
                    continue
                bid, ask = quotes[ticker][entry]
                p = float(norm.sf((float(c["threshold"]) + 0.05 - mean) / sigma))
                predictions.append(
                    {
                        "model": model,
                        "event": event["event"],
                        "target": event["target"],
                        "ticker": ticker,
                        "decision": event["decision"],
                        "entry": entry,
                        "p": p,
                        "mean": mean,
                        "sigma": sigma,
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[ticker]["result"] == "yes"),
                        "snapshot_vintage": forecast["snapshot_vintage"],
                        "calibration_targets": forecast["calibrated"]["calibration_targets"],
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
    audit_path, parameters_path = OUT / "input_audit.json", OUT / "forecast_parameters.json"
    audit = json.loads(audit_path.read_text())
    forecasts = json.loads(parameters_path.read_text())
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != audit["admitted_contracts"]:
        raise ValueError("Incomplete CPI collection")
    if collection["input_audit_sha256"] != hashlib.sha256(audit_path.read_bytes()).hexdigest():
        raise ValueError("CPI quote cohort changed")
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
        Path("scripts/kalshi_cpi_base_model.py"),
        Path("scripts/extract_cpi_vintages.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
    ]
    manifest = {
        "original_ids": [49],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "events": audit["admitted_events"],
        "contracts": audit["admitted_contracts"],
        "later_event_ids": sorted(later),
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(
            set(
                hashes
                + qhashes
                + [m["sha256"] for _, m in RawStore().iter_records("alfred_cpi_v1")]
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
