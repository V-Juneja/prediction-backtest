"""Summarize the frozen PPI test without promoting small-sample wins."""

import json
from collections import defaultdict

from scripts.kalshi_ppi_replay import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    later = set(manifest["later_event_ids"])
    lines = [
        "# Lagged energy/intermediate-demand PPI proxy (#46)",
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
        "Bets are hypothetical positions of up to 100 contracts with $100 committed per event and a $10,000 cash-funded account. Generic taker fees are included; stress adds two cents per contract. Win means positive net settlement profit. No fixed-dollar stake or executable size is established.",
        "",
        "Only one of three admitted events has an eligible entry quote in the registered six-hour window. Both fitted models abstain there because their modeled net edge is below five cents; the last-change control takes one losing trade. Zero model trades do not supply a profit-per-trade estimate, win rate or evidence of profitability. Two quote-missing events are not zero-return observations.",
        "",
        "The first index-only source version produced no forecasts because printed precision could not certify enough labels. The documented v2 source amendment supplements eighty ambiguous older labels with dated BLS first-release headlines; model, history, calibration, entry, sizing and split parameters are unchanged. All 438 dated snapshots and all 39 admitted quote windows are preserved. Fifteen contracts without explicit headline-final-demand definitions are excluded.",
        "",
        "Training vectors each use their own pre-release as-of snapshot and sixty older first-release labels. Forecast calibration uses up to twenty-four older prequential errors. Three 2026 event dates and only one usable quote are extremely weak coverage. Source availability is assumed at next New York midnight; schedule alignment is retrospective. Current ECONSTAT rules do not authenticate original rule versions. No executable size, live performance or contemporaneous commodity-feed edge is established.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
