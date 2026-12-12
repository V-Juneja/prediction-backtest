"""Paired forecast-score comparison on common contracts, with weekly blocks.

These are exploratory diagnostics, not causal proof or a profitability test.
"""

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path("reports/kalshi/weather_variant_replay_v1")


def weekly_interval(events):
    groups = defaultdict(list)
    for e in events:
        dt = datetime.fromtimestamp(e["entry"], UTC)
        iso = dt.isocalendar()
        groups[(iso.year, iso.week)].append(e["delta_brier_new_minus_old"])
    blocks = list(groups.values())
    if len(blocks) < 5:
        return len(blocks), None
    rng = np.random.default_rng(42)
    means = []
    for _ in range(2000):
        chosen = rng.integers(0, len(blocks), len(blocks))
        sample = [v for i in chosen for v in blocks[i]]
        means.append(np.mean(sample))
    return len(blocks), np.quantile(means, [0.025, 0.975]).tolist()


def main():
    preds = json.loads((ROOT / "predictions.json").read_text())
    manifest = json.loads((ROOT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    summary = []
    for lag in (6, 12):
        for split in ("development", "later_evaluation"):
            old = {
                (r["event"], r["ticker"], r["entry"]): r
                for r in preds
                if r["model"] == f"prior_at_update_time:lag{lag}h"
                and r["major_update"]
                and (r["event"] in later) == (split == "later_evaluation")
            }
            new = {
                (r["event"], r["ticker"], r["entry"]): r
                for r in preds
                if r["model"] == f"forecast_update:lag{lag}h"
                and r["major_update"]
                and (r["event"] in later) == (split == "later_evaluation")
            }
            groups = defaultdict(list)
            for key in sorted(set(old) & set(new)):
                a, b = old[key], new[key]
                y = a["outcome"]
                mid = (a["bid"] + a["ask"]) / 2
                groups[a["event"]].append(
                    {
                        "entry": a["entry"],
                        "new": (b["p"] - y) ** 2,
                        "old": (a["p"] - y) ** 2,
                        "market": (mid - y) ** 2,
                    }
                )
            events = []
            for event, rows in groups.items():
                events.append(
                    {
                        "event": event,
                        "entry": rows[0]["entry"],
                        "delta_brier_new_minus_old": float(
                            np.mean([r["new"] - r["old"] for r in rows])
                        ),
                        "delta_brier_new_minus_market": float(
                            np.mean([r["new"] - r["market"] for r in rows])
                        ),
                    }
                )
            nblocks, ci = weekly_interval(events)
            summary.append(
                {
                    "lag_hours": lag,
                    "split": split,
                    "common_contract_forecasts": sum(map(len, groups.values())),
                    "events": len(events),
                    "week_blocks": nblocks,
                    "mean_event_delta_brier_new_minus_old": float(
                        np.mean([e["delta_brier_new_minus_old"] for e in events])
                    )
                    if events
                    else None,
                    "mean_event_delta_brier_new_minus_market": float(
                        np.mean([e["delta_brier_new_minus_market"] for e in events])
                    )
                    if events
                    else None,
                    "unadjusted_week_block_ci_new_minus_old": ci,
                    "interpretation": "Negative score difference favors the newer forecast; CI is exploratory with few week blocks and no multiple-comparison adjustment",
                }
            )
    result = {
        "scope": "Paired proper-score control at identical entry times, on major-update days; no fill or causal-edge proof",
        "comparisons": summary,
    }
    (ROOT / "paired_controls.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
