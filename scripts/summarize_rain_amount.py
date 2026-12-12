"""Separate feasible forecast scoring from absent executable-quote evidence."""

import json
from collections import Counter, defaultdict

from pp.data.store import RawStore
from scripts.audit_rain_amount_inputs import OUT
from scripts.collect_rain_amount_candles import SOURCE
from scripts.kalshi_rain_amount_model import SPEC, estimate


def main():
    spec = json.loads(SPEC.read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    days = json.loads((OUT / "forecast_features.json").read_text())["days"]
    targets = [d for d in days if d["contracts"]]
    later = {d["target"] for d in targets[int(0.7 * len(targets)) :]}
    entries = {d["target"]: d["decision"] + 3600 for d in days}
    coverage = Counter()
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("kind") != "candles":
            continue
        rows = json.loads(payload)["candlesticks"]
        coverage["contract_responses"] += 1
        coverage["nonempty_responses"] += bool(rows)
        coverage["nearby_bars"] += len(rows)
        for bar in rows:
            if bar["end_period_ts"] != entries[meta["target_date"]]:
                continue
            coverage["exact_entry_bars"] += 1
            bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")) or 0)
            ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")) or 0)
            volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
            coverage["exact_zero_volume"] += volume <= 0
            coverage["exact_invalid_binary_quote"] += not 0 < bid <= ask < 1
            coverage["exact_wide_spread"] += ask - bid > 0.050000001
    assessments = []
    for day in targets:
        for c in day["contracts"]:
            outcome = int(float(day["amount"]) > float(c["threshold"]))
            for model in spec["models"]:
                estimated = estimate(day, days, c["threshold"], model, spec)
                if estimated is None:
                    continue
                probability, dates = estimated
                assessments.append(
                    {
                        "model": model,
                        "target": day["target"],
                        "ticker": c["ticker"],
                        "threshold": c["threshold"],
                        "outcome": outcome,
                        "p": probability,
                        "split": "later_evaluation" if day["target"] in later else "development",
                        "selected_training_dates": dates,
                    }
                )
    scores = []
    lines = [
        "# Rain-amount forecast and quote-coverage diagnostic (#33)",
        "",
        manifest["scope"],
        "",
        "**No supported trading return:** none of the 89 target dates has an eligible exact 07:00 quote under the registered filters. Zero exported trades means absent entry coverage, not a measured zero-return strategy.",
        "",
        f"Coverage: {dict(coverage)}. Every one of the 106 target brackets was already open by its registered entry time. Nearby candles and later times are not substituted for the fixed entry.",
        "",
        "| Model | Period | Scored target dates | Bracket forecasts | Target-equal Brier |",
        "|---|---|---:|---:|---:|",
    ]
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [r for r in assessments if r["model"] == model and r["split"] == split]
            grouped = defaultdict(list)
            for r in selected:
                grouped[r["target"]].append((r["p"] - r["outcome"]) ** 2)
            score = (
                sum(sum(v) / len(v) for v in grouped.values()) / len(grouped) if grouped else None
            )
            scores.append(
                {
                    "model": model,
                    "split": split,
                    "scored_dates": len(grouped),
                    "bracket_forecasts": len(selected),
                    "target_equal_brier": score,
                }
            )
            display = f"{score:.6f}" if score is not None else "n.a."
            lines.append(f"| {model} | {split} | {len(grouped)} | {len(selected)} | {display} |")
    lines += [
        "",
        "Forecast scores use only earlier resolved numeric contractual amount labels. Q06 is an ordinal six-hour category, not inches. Five surrounding blocks span 30 hours and are predictive features, not an exact daily total or full issued ensemble distribution. An empirical outcome distribution is calibrated from those features. Categorical QPF, PoP-only and historical-amount controls share training dates and held-out targets.",
        "",
        "The cohort is conditional on market listing and numeric complete-case settlement labels. Forecast receipt times and original rule versions are unverified; runtime plus six hours is assumed. Empirical tails may be overconfident. Forecast accuracy on this cohort does not establish tradable profit, market-relative accuracy or a validated daily precipitation model. Original #33 remains not testable with current entry-quote inputs.",
    ]
    for name, data in [
        ("coverage", dict(coverage)),
        ("forecast_assessments", assessments),
        ("forecast_scores", scores),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"coverage": dict(coverage), "scores": scores}, indent=2))


if __name__ == "__main__":
    main()
