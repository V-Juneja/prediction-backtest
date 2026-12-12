"""Summarize the frozen PPI test without promoting small-sample wins."""

import json
from collections import defaultdict

from scripts.extract_spf_dispersion import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    later = set(manifest["later_event_ids"])
    lines = [
        "# GDP survey forecaster dispersion (#53)",
        "",
        manifest["scope"],
        "",
        f"Rule-admitted events: {manifest['events']}. Quote diagnostics: {manifest['diagnostics']}.",
        "",
        "| Model | Period | Bets | Wins | Net after fees | Mean net/bet | Mean cost/bet | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    metrics = []
    for r in results:
        if r["slippage"] != 0:
            continue
        selected = [t for t in trades if t["strategy"] == r["model"] and t["split"] == r["split"]]
        n = len(selected)
        stress = next(
            x
            for x in results
            if x["model"] == r["model"] and x["split"] == r["split"] and x["slippage"] == 0.02
        )
        scores = defaultdict(list)
        for p in predictions:
            if p["model"] == r["model"] and (p["event"] in later) == (
                r["split"] == "later_evaluation"
            ):
                scores[p["event"]].append(
                    ((p["p"] - p["outcome"]) ** 2, ((p["bid"] + p["ask"]) / 2 - p["outcome"]) ** 2)
                )
        brier = [
            sum(sum(v[i] for v in rows) / len(rows) for rows in scores.values()) / len(scores)
            if scores
            else None
            for i in (0, 1)
        ]
        m = {
            "model": r["model"],
            "split": r["split"],
            "bets": n,
            "wins": sum(t["net"] > 0 for t in selected),
            "net": r["net"],
            "mean_net_per_bet": r["net"] / n if n else None,
            "mean_cost_per_bet": sum(t["cost"] for t in selected) / n if n else None,
            "stress_net": stress["net"],
            "scored_events": len(scores),
            "forecast_brier_event_equal": brier[0],
            "market_brier_event_equal": brier[1],
        }
        metrics.append(m)
        avg = f"${m['mean_net_per_bet']:.2f}" if n else "n.a."
        cost = f"${m['mean_cost_per_bet']:.2f}" if n else "n.a."
        lines.append(
            f"| {r['model']} | {r['split']} | {n} | {m['wins']} | ${r['net']:.2f} | {avg} | {cost} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "The dispersion model and matched mean-only control select the same thirteen positions: eight earlier losses totaling $111.89, then five later positions earning $50.45. Across all periods each loses $61.44 ($4.73/order on average), with one profitable order. Two-cent entry stress produces -$127.89 earlier and +$40.45 later, -$87.44 total. Dispersion changes probability estimates but supplies no added trading value in this sample.",
        "",
        "Fifteen explicit advance-estimate events and164 contracts are admitted. Every fixed pre-release hourly window was collected. Two events lack eligible quotes and are not zero-return observations. Both models use identical event cohorts, delayed entry times, a $100 report-event cap, maximum100 contracts/order and $10,000 cash-funded account. They hold to settlement and do not search later prices for an entry.",
        "",
        "The official individual GDP forecasts and current-quarter dispersion values agree for140 survey quarters. Forty-nine advance-release labels are qualified; an older2014Q2 disagreement between the two first-release sources is excluded before price replay. Excel error cells are missing values, not the numeric code42. Current-quarter growth is computed within each person from RGDP2/RGDP1, and the IQR uses the verified percentile convention. No later-horizon or revised-realization substitution is used.",
        "",
        "The model fits thirty to forty older quarter errors. Both variants share a mean-bias correction and Student-t degrees of freedom. Dispersion variance uses nonnegative least squares on older IQR squared; the control uses sample error variance. Raw participant membership, growth/quantiles and the constrained variance solution are independently checked. This uncertainty specification is not guaranteed probability calibration.",
        "",
        "Forecast availability is conservatively assigned to the first day after the survey quarter ends, consistent with documented mid-quarter survey timing. Original publication receipts and historical workbook edits remain unverified. The same GDP events and outcomes were previously explored; this pre-release comparison is not an independent prospective holdout. Generic fees, original rule/calendar versions and candle fill/depth uncertainty remain limitations.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
