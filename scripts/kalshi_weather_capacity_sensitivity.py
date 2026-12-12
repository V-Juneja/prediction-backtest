"""Order-size / prior-hour-volume sensitivities for the positive weather proxy.

Historical volume is not displayed depth. This checks fragility, not capacity
or execution. Signals remain fixed; no later price or payoff selects an order.
"""

import json
from collections import defaultdict
from pathlib import Path

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import load, timestamp

ROOT = Path("reports/kalshi/weather_variant_replay_v1")


def main():
    predpath = ROOT / "predictions.json"
    preds = json.loads(predpath.read_text())
    manifest = json.loads((ROOT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    markets, quotes, _, _ = load()
    signals = defaultdict(list)
    for r in preds:
        if (
            not r["model"].startswith(("forecast_update:", "prior_at_update_time:"))
            or not r["major_update"]
            or r["event"] not in later
        ):
            continue
        choices = [
            (r["p"] - r["ask"] - fee(r["ask"]), "yes", r["ask"]),
            ((1 - r["p"]) - (1 - r["bid"]) - fee(1 - r["bid"]), "no", 1 - r["bid"]),
        ]
        for edge, side, price in choices:
            if edge >= 0.05:
                signals[(r["model"], r["event"])].append(
                    (edge, r["ticker"], side, price, r["entry"])
                )
    orders = defaultdict(list)
    volumes = {}
    for (model, event), options in signals.items():
        _, t, side, price, entry = max(options, key=lambda o: (o[0], o[1], o[2]))
        vol = quotes[t][entry][2]
        volumes[(model, event)] = vol
        orders[model].append(
            Order(
                model,
                event,
                entry,
                timestamp(markets[t]["settlement_ts"]),
                (Leg(t, side, price, float(markets[t]["result"] == side)),),
            )
        )
    result = []
    for model, values in sorted(orders.items()):
        for units in (1, 10, 100):
            for minimum_volume in (0, 100, 1000):
                selected = [o for o in values if volumes[(model, o.event)] >= minimum_volume]
                for slip in (0, 0.02):
                    stats, _ = simulate(selected, contracts=units, slippage=slip)
                    stats.update(
                        model=model,
                        units_cap=units,
                        minimum_observed_entry_hour_volume=minimum_volume,
                        slippage=slip,
                        split="later_evaluation",
                    )
                    result.append(stats)
    output = {
        "scope": "Retrospective order-size and historical-volume proxy, not available-depth or fill proof",
        "results": result,
        "observed_entry_volumes": [
            dict(model=m, event=e, entry_hour_volume=v) for (m, e), v in volumes.items()
        ],
        "caveats": [
            "Entry-hour traded volume is observed before entry, but is not remaining quote size",
            "Venue-specific historical fee schedules unaudited",
            "No annualized or unlimited-capital claims",
            "Repeated sizes/filters are sensitivities, not independent strategies",
        ],
    }
    (ROOT / "capacity_sensitivity.json").write_text(json.dumps(output, indent=2))
    print("Wrote", len(result), "size/volume/cost sensitivities")


if __name__ == "__main__":
    main()
