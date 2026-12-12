"""Joint national/state polling signals with a shared election exposure cap."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_joint_poll_contracts import FEC, OUT, catalog
from scripts.collect_joint_poll_candles import SOURCE
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_hourly_quote_inputs import load
from scripts.kalshi_joint_poll_model import SPEC


def replay(contracts, markets, quotes, forecasts, spec):
    by_decision = defaultdict(list)
    for row in forecasts:
        by_decision[row["decision"]].append(row)
    attempted = defaultdict(set)
    orders, predictions = defaultdict(list), []
    diagnostics = defaultdict(int)
    for decision, rows in sorted(by_decision.items()):
        times = sorted(
            {
                t
                for c in contracts
                for t in quotes.get(c["ticker"], {})
                if decision + 3600 <= t <= decision + 6 * 3600
            }
        )
        if not times:
            diagnostics["no_entry_quotes"] += 1
            continue
        entry = times[0]
        for model in spec["models"]:
            forecast = next(r for r in rows if r["model"] == model)
            parameters = forecast["p_dem"]
            options = []
            for c in contracts:
                if (
                    c["jurisdiction"] in attempted[model]
                    or c["jurisdiction"] not in parameters
                    or entry not in quotes.get(c["ticker"], {})
                ):
                    continue
                p = (
                    parameters[c["jurisdiction"]]
                    if c["party"] == "Democratic"
                    else 1 - parameters[c["jurisdiction"]]
                )
                bid, ask = quotes[c["ticker"]][entry]
                predictions.append(
                    {
                        "model": model,
                        "jurisdiction": c["jurisdiction"],
                        "direct_poll_observed": c["jurisdiction"]
                        in forecast["observed_jurisdictions"],
                        "ticker": c["ticker"],
                        "decision": decision,
                        "entry": entry,
                        "p": p,
                        "outcome": int(markets[c["ticker"]]["result"] == "yes"),
                        "bid": bid,
                        "ask": ask,
                    }
                )
                for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = winp - price - fee(price)
                    if edge >= spec["minimum_net_edge"]:
                        options.append((edge, c["ticker"], side, price, winp, c["jurisdiction"]))
            if options:
                _, ticker, side, price, winp, state = max(options)
                attempted[model].add(state)
                orders[model].append(
                    Order(
                        model,
                        spec["portfolio_event"],
                        entry,
                        timestamp(markets[ticker]["settlement_ts"]),
                        (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                        forecast_win_probability=winp,
                    )
                )
    return orders, predictions, dict(diagnostics)


def main():
    spec = json.loads(SPEC.read_text())
    spec.update(
        bankroll=10000,
        event_cash_cap=100,
        max_contracts=100,
        minimum_net_edge=0.05,
        portfolio_event="US_PRES_2024_joint_cluster",
        slippage_per_entry=[0, 0.01, 0.02],
    )
    # Numeric adapter mirrors the execution constants in the frozen prose specification.
    audit_path = OUT / "contract_audit.json"
    audit = json.loads(audit_path.read_text())
    collection = json.loads((OUT / "collection.json").read_text())
    if (
        not collection["complete"]
        or collection["contracts"] != audit["admitted_contracts"]
        or collection["input_audit_sha256"] != hashlib.sha256(audit_path.read_bytes()).hexdigest()
    ):
        raise ValueError("Incomplete/changed quote cohort")
    markets, hashes = catalog()
    quotes, qhashes, quality = load(SOURCE, markets)
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    orders, predictions, diagnostics = replay(audit["contracts"], markets, quotes, forecasts, spec)
    results, trades = [], []
    for model in spec["models"]:
        for slip in spec["slippage_per_entry"]:
            stats, rows = simulate(
                orders[model],
                bankroll=spec["bankroll"],
                event_cap=spec["event_cash_cap"],
                contracts=spec["max_contracts"],
                slippage=slip,
            )
            results.append(
                dict(stats, model=model, split="frozen_historical_evaluation", slippage=slip)
            )
            if slip == 0:
                trades.extend(dict(r, split="frozen_historical_evaluation") for r in rows)
    files = [
        SPEC,
        FEC,
        Path(__file__),
        audit_path,
        OUT / "forecast_parameters.json",
        OUT / "calibration.json",
        Path("scripts/kalshi_joint_poll_model.py"),
        Path("scripts/kalshi_poll_model.py"),
        Path("scripts/audit_joint_poll_contracts.py"),
        Path("data/derived/poll_aggregation_v1/fec_2024.json"),
        Path("scripts/extract_archived_538_polls.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
    ]
    manifest = {
        "original_ids": [73],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "jurisdictions": audit["jurisdictions"],
        "contracts": audit["admitted_contracts"],
        "correlated_election_clusters": 1,
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(
            set(
                hashes
                + qhashes
                + [
                    m["sha256"]
                    for source in (
                        "fivethirtyeight_wayback_v1",
                        "fivethirtyeight_polls_v1",
                        "fec_presidential_v1",
                        "kalshi_joint_election_terms_v1",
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
