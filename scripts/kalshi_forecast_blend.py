"""Original #100: equal-weight blend with matched component controls."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import load, timestamp
from scripts.kalshi_weather_replication import inputs

OUT = Path("reports/kalshi/forecast_blend_v1")
SPEC = Path("experiments/specs/forecast_blend_v1.json")


def combine(predictions, spec):
    if (
        len(spec["weights"]) != len(spec["components"])
        or not np.isclose(sum(spec["weights"]), 1)
        or any(w < 0 for w in spec["weights"])
    ):
        raise ValueError("Invalid blend weights")
    groups = defaultdict(dict)
    for row in predictions:
        for kind in spec["kinds"]:
            for component in spec["components"]:
                if row["model"] != f"{kind}:{component}:lag{spec['observation_lag_minutes']}m":
                    continue
                if (
                    row["decision"] >= row["entry"]
                    or row["latest_observation"]
                    > row["decision"] - spec["observation_lag_minutes"] * 60
                ):
                    raise ValueError("Forecast uses unavailable observation or entry time")
                key = (kind, row["event"], row["ticker"], row["decision"], row["entry"])
                if component in groups[key]:
                    raise ValueError("Duplicate component forecast")
                groups[key][component] = row
    common = []
    missing = 0
    for key, rows in sorted(groups.items()):
        if set(rows) != set(spec["components"]):
            missing += 1
            continue
        first = rows[spec["components"][0]]
        if any(
            any(row[field] != first[field] for field in ("bid", "ask", "outcome"))
            for row in rows.values()
        ):
            raise ValueError("Mismatched component quote or outcome")
        probabilities = {component: rows[component]["p"] for component in spec["components"]}
        if any(not np.isfinite(p) or not 0 <= p <= 1 for p in probabilities.values()):
            raise ValueError("Invalid component probability")
        probabilities["equal_blend"] = sum(
            weight * probabilities[component]
            for weight, component in zip(spec["weights"], spec["components"], strict=True)
        )
        common.append(
            {
                "kind": key[0],
                "event": first["event"],
                "ticker": first["ticker"],
                "decision": first["decision"],
                "entry": first["entry"],
                "bid": first["bid"],
                "ask": first["ask"],
                "outcome": first["outcome"],
                "probabilities": probabilities,
            }
        )
    return common, missing


def make_orders(common, markets, spec):
    choices = defaultdict(list)
    for row in common:
        ticker = row["ticker"]
        if row["outcome"] != int(markets[ticker]["result"] == "yes"):
            raise ValueError("Forecast outcome differs from raw market label")
        if row["entry"] >= timestamp(markets[ticker]["close_time"]):
            continue
        for model, p in row["probabilities"].items():
            name = f"{row['kind']}:{model}"
            for side, price, winp in [("yes", row["ask"], p), ("no", 1 - row["bid"], 1 - p)]:
                edge = winp - price - fee(price)
                if edge >= spec["minimum_net_edge"]:
                    choices[(name, row["event"])].append(
                        (edge, ticker, side, price, winp, row["entry"])
                    )
    orders = defaultdict(list)
    for (name, event), options in sorted(choices.items()):
        entries = {o[-1] for o in options}
        if len(entries) != 1:
            raise ValueError("Multiple entry times in one forecast event")
        _, ticker, side, price, winp, entry = max(options, key=lambda o: (o[0], o[1], o[2]))
        orders[name].append(
            Order(
                name,
                event,
                entry,
                timestamp(markets[ticker]["settlement_ts"]),
                (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                forecast_win_probability=winp,
            )
        )
    return orders


def main():
    spec = json.loads(SPEC.read_text())
    paths = [
        Path("reports/kalshi/intraday_weather_v2/predictions.json"),
        Path("reports/kalshi/intraday_weather_v2/manifest.json"),
        Path("reports/kalshi/weather_replication_v1/predictions.json"),
    ]
    predictions = json.loads(paths[0].read_text()) + json.loads(paths[2].read_text())
    previous = json.loads(paths[1].read_text())
    common, missing = combine(predictions, spec)
    oldm, _, _, _ = load(("kalshi", "kalshi_low_nyc", "kalshi_low_nyc_all_brackets"))
    newm, *_ = inputs()
    markets = oldm | newm
    orders = make_orders(common, markets, spec)
    extension = {p["event"] for p in json.loads(paths[2].read_text())}
    later = set().union(*map(set, previous["later_event_ids_by_kind"].values()))

    def split(event):
        return (
            "extension_reused"
            if event in extension
            else "later_evaluation"
            if event in later
            else "development"
        )

    results, trades, scores = [], [], []
    for kind in spec["kinds"]:
        for model in [*spec["components"], "equal_blend"]:
            name = f"{kind}:{model}"
            for cohort in ("development", "later_evaluation", "extension_reused"):
                selected = [o for o in orders[name] if split(o.event) == cohort]
                for slip in spec["slippage_per_entry"]:
                    stats, rows = simulate(selected, slippage=slip)
                    stats.update(model=name, split=cohort, slippage=slip)
                    results.append(stats)
                    if slip == 0:
                        trades.extend(dict(r, split=cohort) for r in rows)
                event_scores = defaultdict(list)
                for row in common:
                    if row["kind"] == kind and split(row["event"]) == cohort:
                        event_scores[row["event"]].append(
                            (row["probabilities"][model] - row["outcome"]) ** 2
                        )
                scores.append(
                    {
                        "model": name,
                        "split": cohort,
                        "events": len(event_scores),
                        "event_average_brier": float(
                            np.mean([np.mean(v) for v in event_scores.values()])
                        )
                        if event_scores
                        else None,
                    }
                )
    manifest = {
        "original_ids": [100],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "source_sha256": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
        "common_rows": len(common),
        "unmatched_component_rows": missing,
        "limitations": spec["limitations"],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("scores", scores),
        ("predictions", common),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            [r for r in results if r["split"] != "development" and r["slippage"] == 0], indent=2
        )
    )


if __name__ == "__main__":
    main()
