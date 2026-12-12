"""Report claims forecasts with matched controls and explicit input exclusions."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

OUT = Path("reports/kalshi/claims_calendar_v1")


def main():
    results = json.loads((OUT / "results.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    scores = []
    metrics = []
    lines = [
        "# Weekly claims calendar model (#48)",
        "",
        manifest["scope"],
        "",
        f"Catalog events: {manifest['catalog_events']}; original DOL first releases: {manifest['first_release_count']}; events with common calibrated forecasts: {manifest['forecast_events']}. Missing or inconsistent data remain exclusions: {manifest['excluded']}.",
        "",
        "| Model | Period | Bets | Wins | Net | Mean net/bet | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        if row["slippage"] != 0:
            continue
        selected = [
            t for t in trades if t["strategy"] == row["model"] and t["split"] == row["split"]
        ]
        n = len(selected)
        wins = sum(t["net"] > 0 for t in selected)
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
                "mean_net_per_bet": row["net"] / n if n else None,
                "net": row["net"],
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
        "The model uses first-report advance seasonally adjusted claims, not revised historical tables. Publication-header time plus 24 hours is assumed availability; original publication receipt and original PDF bytes are not timestamp-authenticated. All forecasts require four consecutive older weekly targets, thirty older training examples and twenty earlier prequential calibration errors.",
        "",
        "The calendar Ridge includes lag level, trailing-four mean, recent change, observed-holiday indicators for the target/prior week, and Wednesday publication. The autoregressive Ridge control has identical alpha/scaling/training but excludes calendar features. The trailing-four control supplies a simpler benchmark. All three share the same prediction cohort and exact 13:00 UTC entry the day before the contract-ticker release date. Missing exact quotes are not replaced by later favorable quotes.",
        "",
        "Dates in contract tickers are treated as scheduled release dates. Their original pre-decision schedule vintages are unverified. Official PDF target week/date and first-print value must agree with contract rules and available settlement labels before admission. The archive is short and holiday observations sparse; neither profit nor one proper-score comparison proves calendar value.",
        "",
        "Results use a $10,000 starting account, at most 100 units and $100 per event, generic fees and hypothetical candle-close fills. Mean profit per bet depends on those units and prices. Controls and variants overlap; they are not independent opportunities.",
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
