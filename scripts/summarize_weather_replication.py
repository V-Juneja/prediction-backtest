"""Replication summary with paired scoring and week-cluster uncertainty."""

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path("reports/kalshi/weather_replication_v1")


def week(ts):
    value = datetime.fromtimestamp(ts, UTC).isocalendar()
    return f"{value.year}-W{value.week:02}"


def main():
    results = json.loads((ROOT / "results.json").read_text())
    trades = json.loads((ROOT / "trades.json").read_text())
    predictions = json.loads((ROOT / "predictions.json").read_text())
    manifest = json.loads((ROOT / "manifest.json").read_text())
    clustered = {}
    for model in sorted({r["model"] for r in results}):
        blocks = defaultdict(lambda: [0.0, 0.0])
        for row in trades:
            if row["strategy"] == model:
                block = blocks[week(row["entered"])]
                block[0] += row["net"]
                block[1] += row["cost"]
        values = np.array(list(blocks.values()))
        interval = None
        if len(values) >= 4:
            rng = np.random.default_rng(42)
            samples = values[rng.integers(0, len(values), size=(10000, len(values)))].sum(axis=1)
            valid = samples[:, 1] > 0
            interval = np.quantile(samples[valid, 0] / samples[valid, 1], [0.025, 0.975]).tolist()
        clustered[model] = {"week_blocks": dict(blocks), "roi_interval_unadjusted": interval}
    paired = []
    for lag in (6, 12):
        maps = {
            model: {
                (p["event"], p["ticker"], p["entry"]): p
                for p in predictions
                if p["model"] == f"{model}:lag{lag}h" and p["major_update"]
            }
            for model in ("forecast_update", "prior_at_update_time")
        }
        blocks = defaultdict(list)
        event_scores = defaultdict(list)
        for key in sorted(maps["forecast_update"].keys() & maps["prior_at_update_time"].keys()):
            new, old = (maps[m][key] for m in ("forecast_update", "prior_at_update_time"))
            delta = (new["p"] - new["outcome"]) ** 2 - (old["p"] - old["outcome"]) ** 2
            event_scores[key[0]].append(delta)
            blocks[week(key[2])].append(delta)
        # Equal weight to each event, then resample whole weeks.
        byweek = defaultdict(list)
        for event, values in event_scores.items():
            record = next(p for p in maps["forecast_update"].values() if p["event"] == event)
            byweek[week(record["entry"])].append(float(np.mean(values)))
        interval = None
        if len(byweek) >= 4:
            values = list(byweek.values())
            rng = np.random.default_rng(42)
            samples = [
                np.mean([x for i in rng.integers(0, len(values), len(values)) for x in values[i]])
                for _ in range(10000)
            ]
            interval = np.quantile(samples, [0.025, 0.975]).tolist()
        paired.append(
            {
                "lag_hours": lag,
                "common_events": len(event_scores),
                "week_blocks": len(byweek),
                "brier_update_minus_prior": float(
                    np.mean([np.mean(v) for v in event_scores.values()])
                )
                if event_scores
                else None,
                "week_interval_unadjusted": interval,
            }
        )
    (ROOT / "uncertainty.json").write_text(
        json.dumps({"clustered": clustered, "paired_scores": paired}, indent=2)
    )
    lines = [
        "# Frozen weather replication",
        "",
        "Historical replication for October 7–December 5, 2026. Parameters and five strategy dependencies were frozen before collecting this period. This is not a prospective untouched holdout.",
        "",
        f"Usable labeled dates: high {len(manifest['high_dates'])}/60; low observations {len(manifest['low_dates'])}/60. Dates without eligible quotes cannot produce simulated orders.",
        "",
        "All results assume candle-close fills, generic fees, up to 100 contracts and $100 cash per event on a $10,000 starting account. ROI uses committed cost, not the whole account. Slippage stress adds two cents to each entry. No execution size, original receipt time or profitability guarantee is established.",
        "",
        "| Rule | Trades | Net | Account return | Cost ROI | Net with +2¢ |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        if r["slippage"] != 0:
            continue
        stress = next(x for x in results if x["model"] == r["model"] and x["slippage"] == 0.02)
        lines.append(
            f"| {r['model']} | {r['trades']} | ${r['net']:.2f} | {100 * r['net'] / 10000:.2f}% | {100 * r['roi']:.2f}% | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "Paired Brier differences compare the same contracts and entry times when the frozen major-update trigger fires. Negative favors the update. Week-cluster intervals are unadjusted and do not correct for selection among 100 ideas.",
        "",
    ]
    for p in paired:
        lines.append(
            f"- Lag {p['lag_hours']}h: {p['common_events']} events, {p['week_blocks']} weeks; update-minus-prior Brier {p['brier_update_minus_prior']}; interval {p['week_interval_unadjusted']}."
        )
    lines += [
        "",
        "Earlier exploratory results remain in the original reports. Replication performance must be considered alongside those earlier losses and the profitable older-forecast control. No parameters were retuned.",
    ]
    (ROOT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
