"""Describe title replay controls with explicit season-level dependence."""

import json

from scripts.kalshi_tournament_inputs import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    lines = [
        "# NBA pre-round tournament subset (#64)",
        "",
        manifest["scope"],
        "",
        f"{manifest['seasons']} league seasons, {manifest['contracts']} title contracts and {manifest['decisions']} pre-round decision states; three overlapping/unavailable rounds excluded. Diagnostics: {manifest['diagnostics']}.",
        "",
        "| Model | Period | Trades | Wins | Net after fees | Mean net/trade | Mean cost/trade | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        if r["slippage"] != 0:
            continue
        selected = [t for t in trades if t["strategy"] == r["model"] and t["split"] == r["split"]]
        scored = [
            p
            for p in predictions
            if p["model"] == r["model"]
            and (p["event"] in later) == (r["split"] == "later_evaluation")
        ]
        stress = next(
            x
            for x in results
            if x["model"] == r["model"] and x["split"] == r["split"] and x["slippage"] == 0.02
        )
        n = len(selected)
        m = {
            "model": r["model"],
            "split": r["split"],
            "trades": n,
            "wins": sum(t["net"] > 0 for t in selected),
            "league_seasons": len({t["event"] for t in selected}),
            "net": r["net"],
            "mean_net_per_trade": r["net"] / n if n else None,
            "mean_cost_per_trade": sum(t["cost"] for t in selected) / n if n else None,
            "stress_net": stress["net"],
            "stress_trades": stress["trades"],
            "quote_forecast_brier_descriptive": sum((p["p"] - p["outcome"]) ** 2 for p in scored)
            / len(scored)
            if scored
            else None,
            "quote_market_brier_descriptive": sum(
                ((p["bid"] + p["ask"]) / 2 - p["outcome"]) ** 2 for p in scored
            )
            / len(scored)
            if scored
            else None,
        }
        metrics.append(m)
        avg = f"${m['mean_net_per_trade']:.2f}" if n else "n.a."
        cost = f"${m['mean_cost_per_trade']:.2f}" if n else "n.a."
        lines.append(
            f"| {r['model']} | {r['split']} | {n} | {m['wins']} | ${r['net']:.2f} | {avg} | {cost} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "All trades in each period share a single championship-season outcome. Repeated decisions and multiple teams do not create independent seasons. Both historical samples were previously used for NBA research. Descriptive quote-level Brier values are not independent accuracy estimates or confidence intervals.",
        "",
        "The account starts at $10,000 and all teams in one league season share $100 maximum open cash exposure. Each order is capped at 100 contracts. Capital may be reused only after a held contract settles, so cumulative entry spending can exceed $100. Fee and price stress rerun sizing/cash decisions and may change executed trade counts. No executable candle quantity is proven.",
        "",
        "Opening brackets are reconstructed from first-round seed headings. Future opponents are integrated over all bracket paths, not taken from final results. Ratings and series scores use results only after a fixed assumed 36-hour availability delay. The first eligible quote from decision+1h through +6h and strictly before the next unobserved source game is used, with abstention if no modeled edge exists then. Opening entry is based on retrospective first-tip timing; later entries require exactly8/12/14 completed series and no partial series. Three overlapping/delayed rounds are excluded, leaving five decisions.",
        "",
        "Original bracket publication, final-result receipt times and title rule versions remain unverified. Future Finals home allocation is deliberately averaged until a Finals game is observed. Current title terms include partial cancellation, disqualification and reentry exceptions; this is a normal-completion probability proxy, not unconditional payoff equivalence. No validated live profitability claim follows.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
