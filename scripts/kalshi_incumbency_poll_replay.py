"""Candidate-incumbency correction against a matched polling control."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_poll_contracts import FEC, catalog
from scripts.audit_poll_contracts import OUT as POLL_OUT
from scripts.collect_poll_candles import SOURCE
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_hourly_quote_inputs import load
from scripts.kalshi_incumbency_poll_model import OUT, SPEC
from scripts.kalshi_poll_model import ALIASES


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
        for model in spec["controls"]:
            parameters = {r["state"]: r for r in rows if r["model"] == model}
            options = []
            for c in contracts:
                if (
                    c["state"] in attempted[model]
                    or c["state"] not in parameters
                    or entry not in quotes.get(c["ticker"], {})
                ):
                    continue
                f = parameters[c["state"]]
                p = f["p_dem"] if c["party"] == "Democratic" else 1 - f["p_dem"]
                bid, ask = quotes[c["ticker"]][entry]
                predictions.append(
                    {
                        "model": model,
                        "state": c["state"],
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
                        options.append((edge, c["ticker"], side, price, winp, c["state"]))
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
    spec = dict(
        json.loads(SPEC.read_text()),
        bankroll=10000,
        event_cash_cap=100,
        max_contracts=100,
        minimum_net_edge=0.05,
        portfolio_event="US_PRES_2024_incumbency_cluster",
        slippage_per_entry=[0, 0.01, 0.02],
    )
    audit_path = POLL_OUT / "contract_audit.json"
    audit = json.loads(audit_path.read_text())
    collection = json.loads((POLL_OUT / "collection.json").read_text())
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
    for model in spec["controls"]:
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
        ALIASES,
        FEC,
        Path(__file__),
        audit_path,
        OUT / "forecast_parameters.json",
        OUT / "calibration.json",
        Path("scripts/kalshi_poll_model.py"),
        Path("scripts/kalshi_incumbency_poll_model.py"),
        Path("data/derived/poll_fundamentals_v1/fair2022_text.json"),
        Path("scripts/extract_electoral_vote_polls.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
    ]
    manifest = {
        "original_ids": [79],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "states": audit["states"],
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
                        "electoral_vote_polls_v1",
                        "fair_election_fundamentals_v1",
                        "fivethirtyeight_polls_v1",
                        "fec_presidential_v1",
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
