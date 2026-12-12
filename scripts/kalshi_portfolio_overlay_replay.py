"""Original #98/#99 overlays on fixed archived signals; no independent alpha.

Quarter-Kelly uses as-of forecast probabilities, never outcomes. Correlation-cap
sensitivity groups all temperature brackets in the same event. These base
strategies remain unvalidated; overlays cannot turn that into a proven edge.
"""

import json
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import individual, load

OUT = Path("reports/kalshi/portfolio_overlay_replay_v1")


def main():
    predpath = Path("reports/kalshi/nba_replication_v2/predictions.json")
    preds = json.loads(predpath.read_text())
    nba = defaultdict(list)
    for r in preds:
        p = r["p"]
        choices = [
            (p - r["ask"] - fee(r["ask"]), "yes", r["ask"], p),
            ((1 - p) - (1 - r["bid"]) - fee(1 - r["bid"]), "no", 1 - r["bid"], 1 - p),
        ]
        edge, side, price, winp = max(choices)
        if edge >= 0.05:
            nba[r["model"]].append(
                Order(
                    r["model"],
                    r["event"],
                    r["entry"],
                    r["resolved"],
                    (Leg(r["ticker"], side, price, float(r["outcome"] == (side == "yes"))),),
                    forecast_win_probability=winp,
                )
            )
    results = []
    trades = []
    for model, orders in sorted(nba.items()):
        for bankroll in (1000, 10000):
            for mode in ("fixed", "quarter_kelly"):
                name = f"{model}:{mode}:bankroll{bankroll}"
                chosen = [replace(o, strategy=name) for o in orders]
                for slip in (0, 0.02):
                    stats, rows = simulate(
                        chosen,
                        bankroll=bankroll,
                        slippage=slip,
                        kelly_fraction=0.25 if mode == "quarter_kelly" else None,
                        per_contract_fraction=0.02,
                    )
                    stats.update(
                        strategy=name,
                        split="replication_2025",
                        slippage_per_leg=slip,
                        bankroll=bankroll,
                        event_cash_cap=100,
                        original_id=98,
                        sizing_mode=mode,
                        per_contract_fraction=0.02,
                    )
                    results.append(stats)
                    if slip == 0:
                        trades.extend(dict(r, split="replication_2025") for r in rows)
    markets, quotes, _, hashes = load()
    raw = individual(markets, quotes)["favorite98_no:KXHIGHNY"]
    for cap in (100, 500):
        name = f"weather98_no:eventcap{cap}"
        orders = [replace(o, strategy=name) for o in raw]
        for slip in (0, 0.02):
            stats, rows = simulate(orders, event_cap=cap, slippage=slip)
            stats.update(
                strategy=name,
                split="all_exploratory",
                slippage_per_leg=slip,
                bankroll=10000,
                event_cash_cap=cap,
                original_id=99,
            )
            results.append(stats)
            if slip == 0:
                trades.extend(dict(r, split="all_exploratory") for r in rows)
    manifest = {
        "scope": "Portfolio overlays on already explored, unvalidated forecasts/signals; no standalone alpha or new holdout",
        "input_predictions": str(predpath),
        "weather_input_hashes": hashes,
        "sizing": "Quarter Kelly, 2% of acquisition-cost equity per contract, max 100 units, $100/event; balances $1,000 and $10,000",
        "correlation_caps": "Same weather event committed-cash caps of $100/$500, fixed $10,000 account",
        "caveats": [
            "Forecast probabilities may be wrong",
            "Historical quotes lack depth",
            "Cost-basis drawdown is not full mark-to-market drawdown",
            "Changing sizing changes exposure, not forecast skill",
            "Risk-control parameters are sensitivities, not a selected optimum",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [("manifest", manifest), ("results", results), ("trades", trades)]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
