"""Series-clustered descriptive results for the registered NBA controls."""

import json
from collections import defaultdict

from scripts.kalshi_nba_series_model import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    lines = [
        "# Remaining-games NBA series proxy (#69)",
        "",
        manifest["scope"],
        "",
        f"{manifest['series']} series, {manifest['contracts']} contracts and {manifest['decisions']} registered decision states. Diagnostics: {manifest['diagnostics']}.",
        "",
        "| Model | Period | Trades | Wins | Series traded | Net after fees | Mean net/trade | Net with +2¢ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        if r["slippage"] != 0:
            continue
        selected = [t for t in trades if t["strategy"] == r["model"] and t["split"] == r["split"]]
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
        n, wins = len(selected), sum(t["net"] > 0 for t in selected)
        count = len({t["event"] for t in selected})
        m = {
            "model": r["model"],
            "split": r["split"],
            "trades": n,
            "wins": wins,
            "series_traded": count,
            "win_rate": wins / n if n else None,
            "net": r["net"],
            "mean_net_per_trade": r["net"] / n if n else None,
            "mean_cost_per_trade": sum(t["cost"] for t in selected) / n if n else None,
            "stress_net": stress["net"],
            "scored_series": len(scores),
            "forecast_brier_series_equal": brier[0],
            "market_brier_series_equal": brier[1],
        }
        metrics.append(m)
        avg = f"${m['mean_net_per_trade']:.2f}" if n else "n.a."
        lines.append(
            f"| {r['model']} | {r['split']} | {n} | {wins} | {count} | ${r['net']:.2f} | {avg} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "Trades within the same playoff series share outcomes and are not independent observations. All four contract families share a canonical series exposure cap of $100 at any instant, up to 100 contracts per order, with a $10,000 cash-funded account. Payouts reserve capital until individual contract settlement. Generic fees are included. Stress adds two cents per entry contract, re-running the same order signals and cash sizing.",
        "",
        "The 2025 earlier and 2026 later periods were previously used in NBA research. Neither is a fresh independent replication. The contract universe also differs: 2025 has 24 winner contracts, while 2026 has 24 winner, 120 exact-score, 45 total-games and 76 spread contracts. Cross-year profit changes therefore cannot establish model improvement. Fixture publication is unverified, and result availability is assumed at scheduled start plus 36 hours. Future scores are excluded from prior rating and series-state inputs. Both strength controls and the fair-game control share entry timestamps; the first eligible quote is used without hunting later for an edge.",
        "",
        "Exact payoff recursion covers normal best-of-seven completion. It does not establish cancellation/forfeit payouts, original historical rule versions, executable candle quantity or actual historical fees. No validated live profitability claim follows.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
