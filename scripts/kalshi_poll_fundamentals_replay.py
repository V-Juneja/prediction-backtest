"""National-only fixed blend/control comparison using verified historical quotes."""

import hashlib
import json
from pathlib import Path

from pp.research.replay import simulate
from scripts.audit_joint_poll_contracts import OUT as JOINT_OUT
from scripts.audit_joint_poll_contracts import catalog
from scripts.collect_joint_poll_candles import SOURCE
from scripts.kalshi_hourly_quote_inputs import load
from scripts.kalshi_joint_poll_replay import replay
from scripts.kalshi_poll_fundamentals_model import MODELS, OUT, SPEC


def main():
    audit_path = JOINT_OUT / "contract_audit.json"
    audit = json.loads(audit_path.read_text())
    collection = json.loads((JOINT_OUT / "collection.json").read_text())
    if (
        not collection["complete"]
        or collection["contracts"] != audit["admitted_contracts"]
        or collection["input_audit_sha256"] != hashlib.sha256(audit_path.read_bytes()).hexdigest()
    ):
        raise ValueError("Quote cohort incomplete or changed")
    contracts = [r for r in audit["contracts"] if r["jurisdiction"] == "US"]
    if {r["party"] for r in contracts} != {"Democratic", "Republican"} or len(contracts) != 2:
        raise ValueError("Require two verified national popular-vote contracts")
    markets, hashes = catalog()
    quotes, qhashes, quality = load(SOURCE, markets)
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    spec = dict(
        json.loads(SPEC.read_text()),
        models=list(MODELS),
        bankroll=10000,
        event_cash_cap=100,
        max_contracts=100,
        minimum_net_edge=0.05,
        portfolio_event="US_PRES_2024_fundamentals_cluster",
        slippage_per_entry=[0, 0.01, 0.02],
    )
    orders, predictions, diagnostics = replay(contracts, markets, quotes, forecasts, spec)
    results, trades = [], []
    for model in MODELS:
        for slip in spec["slippage_per_entry"]:
            stats, rows = simulate(
                orders[model], bankroll=10000, event_cap=100, contracts=100, slippage=slip
            )
            results.append(
                dict(stats, model=model, split="exploratory_one_election", slippage=slip)
            )
            if slip == 0:
                trades.extend(dict(r, split="exploratory_one_election") for r in rows)
    supporting = [
        SPEC,
        Path(__file__),
        Path("scripts/kalshi_poll_fundamentals_model.py"),
        Path("scripts/kalshi_joint_poll_replay.py"),
        Path("scripts/kalshi_joint_poll_model.py"),
        Path("scripts/kalshi_poll_model.py"),
        Path("scripts/extract_fair_fundamentals.py"),
        Path("scripts/kalshi_hourly_quote_inputs.py"),
        audit_path,
        OUT / "forecast_parameters.json",
        OUT / "calibration.json",
        OUT / "source_manifest.json",
        Path("data/derived/poll_fundamentals_v1/fundamentals.json"),
    ]
    manifest = {
        "original_ids": [72],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "contracts": len(contracts),
        "correlated_election_clusters": 1,
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "input_sha256": sorted(set(hashes + qhashes)),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in supporting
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
