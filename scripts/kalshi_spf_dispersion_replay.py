"""Original #53 GDP forecaster-dispersion uncertainty replay."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from scipy.stats import t

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_spf_contracts import OUT, catalog
from scripts.collect_spf_candles import SOURCE
from scripts.extract_spf_dispersion import SPEC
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
                if event["decision"] + 3600 <= ts <= event["decision"] + 6 * 3600
                and ts < event["release_ts"]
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
            mean, sigma = forecast["forecast_mean"], forecast["scale"]
            options = []
            for c in event["contracts"]:
                ticker = c["ticker"]
                if entry not in quotes.get(ticker, {}):
                    continue
                bid, ask = quotes[ticker][entry]
                p = float(t.sf((float(c["threshold"]) + 0.05 - mean) / sigma, df=forecast["df"]))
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
                        "source_vintages": {
                            "SPF_target": forecast["target"],
                            "available": forecast["survey_available"],
                        },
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
        raise ValueError("Incomplete GDP dispersion collection")
    if collection["input_audit_sha256"] != hashlib.sha256(audit_path.read_bytes()).hexdigest():
        raise ValueError("GDP dispersion quote cohort changed")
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
        Path("scripts/kalshi_spf_dispersion_model.py"),
        Path("scripts/extract_spf_dispersion.py"),
        Path("scripts/audit_spf_contracts.py"),
        Path("scripts/audit_gdp_contracts.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
        Path("data/derived/spf_dispersion_v1/inputs.json"),
        Path("data/derived/gdpnow_v1/workbook.json"),
        Path("experiments/specs/gdpnow_release_dates_v1.json"),
    ]
    manifest = {
        "original_ids": [53],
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
                + [m["sha256"] for _, m in RawStore().iter_records("spf_dispersion_v1")]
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
