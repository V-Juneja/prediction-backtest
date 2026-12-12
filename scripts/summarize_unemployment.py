"""Summarize fixed-calendar unemployment controls with position-size context."""

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

OUT = Path("reports/kalshi/unemployment_v1")


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    scores = []
    lines = [
        "# Unemployment settled-label baseline (#44)",
        "",
        manifest["scope"],
        "",
        f"Admitted target months: {manifest['events']}; date range {manifest['targets'][0]} through {manifest['targets'][-1]}. Rule exclusions: {manifest['excluded']}.",
        "",
        "| Model | Period | Bets | Wins | Net | Mean net/bet | Mean cost/bet | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        if row["slippage"] != 0:
            continue
        selected = [
            t for t in trades if t["strategy"] == row["model"] and t["split"] == row["split"]
        ]
        n = len(selected)
        stress = next(
            r
            for r in results
            if r["model"] == row["model"] and r["split"] == row["split"] and r["slippage"] == 0.02
        )
        wins = sum(t["net"] > 0 for t in selected)
        average = row["net"] / n if n else 0
        cost = sum(t["cost"] for t in selected) / n if n else 0
        interval = None
        blocks = defaultdict(lambda: [0.0, 0.0])
        for trade in selected:
            entered = datetime.fromtimestamp(trade["entered"], UTC)
            block = blocks[(entered.year, (entered.month - 1) // 3)]
            block[0] += trade["net"]
            block[1] += trade["cost"]
        if len(blocks) >= 4:
            values = np.array(list(blocks.values()))
            rng = np.random.default_rng(42)
            samples = values[rng.integers(0, len(values), (10000, len(values)))].sum(axis=1)
            interval = np.quantile(samples[:, 0] / samples[:, 1], [0.025, 0.975]).tolist()
        metrics.append(
            {
                "model": row["model"],
                "split": row["split"],
                "bets": n,
                "wins": wins,
                "win_rate": wins / n if n else None,
                "net": row["net"],
                "mean_net_per_bet": average,
                "mean_cost_per_bet": cost,
                "stress_net": stress["net"],
                "quarterly_roi_interval_unadjusted": interval,
                "quarter_blocks": len(blocks),
            }
        )
        lines.append(
            f"| {row['model']} | {row['split']} | {n} | {wins} | ${row['net']:.2f} | ${average:.2f} | ${cost:.2f} | ${stress['net']:.2f} |"
        )
        event_scores = defaultdict(list)
        for p in predictions:
            if p["model"] == row["model"] and (p["event"] in later) == (
                row["split"] == "later_evaluation"
            ):
                event_scores[p["event"]].append(
                    ((p["p"] - p["outcome"]) ** 2, ((p["bid"] + p["ask"]) / 2 - p["outcome"]) ** 2)
                )
        if event_scores:
            values = np.array([np.mean(v, axis=0) for v in event_scores.values()])
            scores.append(
                {
                    "model": row["model"],
                    "split": row["split"],
                    "events": len(values),
                    "forecast_brier": float(values[:, 0].mean()),
                    "entry_market_brier": float(values[:, 1].mean()),
                }
            )
    lines += [
        "",
        "Quarter-block resampling intervals are nominal and unadjusted; small samples and strategy selection prevent treating them as validation.",
        "",
    ]
    for metric in metrics:
        if metric["split"] == "later_evaluation":
            lines.append(
                f"- {metric['model']}: {metric['quarter_blocks']} traded quarters; cost-ROI interval {metric['quarterly_roi_interval_unadjusted']}."
            )
    lines += [
        "",
        "All dollar results assume a $10,000 starting account, up to 100 contracts and $100 committed per event. Generic fees are included; two-cent stress is extra entry cost. Average per-bet amounts depend on those position limits and available prices, not a fixed dollar stake. Win rate means positive net settlement profit; it is not an independent forecast-accuracy estimate.",
        "",
        "The rule decides at noon UTC on the first day following the target month. It enters only at the first eligible hourly quote in the next seven days, after at least one hour, and abstains if there is no modeled edge at that timestamp. It does not search later quotes for better PnL. Both models share that entry timestamp.",
        "",
        "Training uses only older target months settled before the decision, with thirteen consecutive months and a one-month step to the current target. It does not use latest revised FRED data. However, retrieved contract metadata can be retrospective, and settlement may reflect fallback provisions. Numeric-threshold omissions are rejected, not reconstructed from ticker names.",
        "",
        "| Model | Period | Scored events | Forecast Brier | Entry-market Brier |",
        "|---|---|---:|---:|---:|",
    ]
    for score in scores:
        lines.append(
            f"| {score['model']} | {score['split']} | {score['events']} | {score['forecast_brier']:.6f} | {score['entry_market_brier']:.6f} |"
        )
    lines += [
        "",
        "These are exploratory historical simulations on a small monthly sample. Candle prices/volume do not prove executable quantity, and the generic fee model is not a verified historical schedule. No live profitability claim is established.",
    ]
    for name, data in [("metrics", metrics), ("scores", scores)]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
