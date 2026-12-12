"""Report the rain occurrence proxy separately from a true ensemble experiment."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path("reports/kalshi/rain_occurrence_v1")


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    scores = []
    lines = [
        "# Daily NYC rain-occurrence proxy (#32)",
        "",
        manifest["scope"],
        "",
        f"Rule-admitted dates: {manifest['catalog_days']}; dates with all exact-issued P06 fields: {manifest['forecast_days']}. Missing forecast dates: {manifest['missing_forecast_dates']}. Input exclusions: {manifest['excluded']}.",
        "",
        "| Model | Period | Bets | Wins | Net | Mean net/bet | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        if row["slippage"] != 0:
            continue
        selected = [
            r for r in trades if r["strategy"] == row["model"] and r["split"] == row["split"]
        ]
        n = len(selected)
        wins = sum(r["net"] > 0 for r in selected)
        stress = next(
            r
            for r in results
            if r["model"] == row["model"] and r["split"] == row["split"] and r["slippage"] == 0.02
        )
        metrics.append(
            {
                "model": row["model"],
                "split": row["split"],
                "bets": n,
                "wins": wins,
                "win_rate": wins / n if n else None,
                "net": row["net"],
                "mean_net_per_bet": row["net"] / n if n else None,
                "stress_net": stress["net"],
            }
        )
        lines.append(
            f"| {row['model']} | {row['split']} | {n} | {wins} | ${row['net']:.2f} | ${row['net'] / n if n else 0:.2f} | ${stress['net']:.2f} |"
        )
        events = defaultdict(list)
        for p in predictions:
            if p["model"] == row["model"] and (p["event"] in later) == (
                row["split"] == "later_evaluation"
            ):
                events[p["event"]].append(
                    ((p["p"] - p["outcome"]) ** 2, ((p["bid"] + p["ask"]) / 2 - p["outcome"]) ** 2)
                )
        if events:
            values = np.array([np.mean(v, axis=0) for v in events.values()])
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
        "NOAA MOS P06 is the chance of measurable precipitation in the preceding six-hour forecast period. The five selected periods cover thirty UTC hours overlapping the contractual day, not an exact daily reporting cycle. The one-minus-product union also assumes independence, so its raw value is only a feature/control, not a guaranteed correct daily probability. The learned calibrator uses older resolved contractual daily outcomes; it cannot remove the need for future validation.",
        "",
        "This tests a single GFS MOS probability proxy, not the original archived-ensemble proposal in full. The true ensemble-member experiment remains unsupported. Numeric Q06 categories are not treated as precipitation inches. Only exact prior-day 12Z KNYC/GFS forecasts are used; missing issuances/periods stay missing. Original forecast receipt, rule versions and reporting-cycle timestamps remain unverified.",
        "",
        "At 06:00 New York time, all three models use the same older resolved training dates, requiring at least thirty observations and five examples of each class. Entry is exactly 07:00; absent quotes are not replaced by later favorable prices. Climatology uses a Beta(1,1) posterior on that same cohort. Training does not require the historical day to have a tradable quote.",
        "",
        "Results assume up to 100 units, $100 event cost, a $10,000 starting account, generic fees and hypothetical candle-close fills. Mean profit per trade depends on those position limits, not a fixed-dollar wager. The chronological period split uses all admitted dates before considering quote availability.",
        "",
        "| Model | Period | Scored events | Forecast Brier | Entry-market Brier |",
        "|---|---|---:|---:|---:|",
    ]
    for score in scores:
        lines.append(
            f"| {score['model']} | {score['split']} | {score['events']} | {score['forecast_brier']:.6f} | {score['entry_market_brier']:.6f} |"
        )
    for name, data in [("metrics", metrics), ("scores", scores)]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
