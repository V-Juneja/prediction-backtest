"""Report the availability subset and its stronger unchanged-report control."""

import json

from scripts.extract_nba_injury_reports import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    lines = ["# NBA official availability changes (#58 subset)", "", "Fixed January report slots produce 117 corrected non-Out-to-Out changes. Timing and prior-identity checks retain 105 changes across 58 games; 25 games lack sufficient role history, leaving 33 forecast games. All 33 have a named-date home contract, a matching official pregame clock and a collected fixed entry window. This is injury availability, not confirmed starting-lineup announcements.", "", "| Model | Period | Orders | Wins | Net | Net/order | +2-cent net |", "|---|---|---:|---:|---:|---:|---:|"]
    for result in results:
        if result["slippage"] != 0:
            continue
        group = [r for r in trades if r["strategy"] == result["model"] and r["split"] == result["split"]]
        stressed = next(r for r in results if r["model"] == result["model"] and r["split"] == result["split"] and r["slippage"] == 0.02)
        scored = [r for r in predictions if r["model"] == result["model"] and ((r["event"] in later) == (result["split"] == "later_evaluation"))]
        metric = {"model": result["model"], "split": result["split"], "trades": len(group), "wins": sum(r["net"] > 0 for r in group), "net": result["net"], "mean_net_per_trade": result["net"] / len(group) if group else None, "stress_net": stressed["net"], "stress_trades": stressed["trades"], "scored_games": len(scored), "forecast_brier": sum((r["p"] - r["outcome"]) ** 2 for r in scored) / len(scored) if scored else None, "market_brier": sum(((r["bid"] + r["ask"]) / 2 - r["outcome"]) ** 2 for r in scored) / len(scored) if scored else None}
        metrics.append(metric)
        avg = f"${metric['mean_net_per_trade']:.2f}" if group else "n.a."
        lines.append(f"| {metric['model']} | {metric['split']} | {len(group)} | {metric['wins']} | ${metric['net']:.2f} | {avg} | ${metric['stress_net']:.2f} |")
    lines += ["", "Across 19 orders, the updated availability model earns $334.95 ($17.63/order), with 13 profitable orders. The same model retaining earlier report states earns $448.10 ($23.58/order), with 14 profitable orders. Both are positive in both slices, but the afternoon update reduces total profit by $113.15. Two-cent stress totals are $296.95 and $410.10. The injury update is not promoted; the earlier-report control is a replication candidate, not an established live expected return.", "", "Player strengths fit 73,433 stints from 3,129 older regular-season games in 2023–2025. Expected roles use only the last ten fully known team boxes under a 48-hour result delay. No current realized starter, minutes or lineup is a feature. Current officially named players can augment the last known roster; unknown identities or insufficient changed-player history exclude a game. Expected minutes are capped at 48 per player and total 240 per team.", "", "Eight earlier 11AM report dates supply 479 participation labels across 54 games. Every status uses a Beta(1,1) playing-probability estimate; two older Out observations later played. An explicit pre-price amendment replaced the initial zero-Out simplification. The same earlier period fits residual bias and standard deviation, with a ten-point floor. This is not prequential uncertainty validation. Independent source and model audits check original RDS conversion, PDF character extraction, past roles, minute allocation and all 66 probabilities.", "", "Entry is the first eligible hourly quote at least one hour after a 15-minute assumed afternoon PDF delivery delay. A first-game-only signal policy is fixed before prices. The control changes only report status inputs, retaining the same later-decision roles. The outcome sample is one month of one season, and many bets share teams and dates. No independent season replication, original response receipts, first-news timestamp, executable depth or live profitability is established.", "", "The primary contract rules name teams and original date, often omitting tip time. The printed official PDF game clock must have one future same-date AM/PM interpretation and match the separate precise schedule. Expiration is never used to infer tip. Current BASKETBALLGAMEWIN terms specify whole-game overtime by default, but are not authenticated January rule versions. This observed normal-binary subset does not model suspension/cancellation fair-price risk or all original-rule outcomes.", "", "Simulation uses the unchanged generic-fee cash engine: $10,000 initial cash, $100 event cost cap, at most 100 units/order, and additional one/two-cent entry stress. The earlier provisional 94-change count was corrected to 117 when a page footer was found replacing carried team identity; a regression check and independent character parser now guard the boundary. No return-selected parameter revision followed the replay."]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
