"""Record the failed role overlay and small positive raw-points control."""

import json

from scripts.kalshi_nba_prop_model import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    metrics = []
    lines = ["# NBA player points (#67 subset)", "", "Prior-minute selection fixes ten players before entry-price collection. Across 233 January source games, 3,613 catalog contracts and 116 player-game forecasts, exact player/threshold and printed-tip checks admit 334 contracts in 78 player-games across 60 games. All fixed minute windows are collected. Eleven games have no eligible first-entry quote; missing quotes are not zero-return observations.", "", "| Model | Period | Orders | Profitable | Net | Net/order | +2-cent net |", "|---|---|---:|---:|---:|---:|---:|"]
    for result in results:
        if result["slippage"] != 0:
            continue
        rows = [r for r in trades if r["strategy"] == result["model"] and r["split"] == result["split"]]
        stress = next(r for r in results if r["model"] == result["model"] and r["split"] == result["split"] and r["slippage"] == 0.02)
        metric = {"model": result["model"], "split": result["split"], "trades": len(rows), "wins": sum(r["net"] > 0 for r in rows), "net": result["net"], "mean_net_per_trade": result["net"] / len(rows) if rows else None, "stress_net": stress["net"], "stress_trades": stress["trades"], "fractional_payout_orders": sum(any(leg["unit_exit_value"] not in (0, 1) for leg in r["legs_detail"]) for r in rows)}
        metrics.append(metric)
        avg = f"${metric['mean_net_per_trade']:.2f}" if rows else "n.a."
        lines.append(f"| {metric['model']} | {metric['split']} | {len(rows)} | {metric['wins']} | ${metric['net']:.2f} | {avg} | ${metric['stress_net']:.2f} |")
    lines += ["", "The role/rate model loses $402.75 on 21 orders (-$19.18/order), with seven profitable orders, and loses in both periods. Two-cent stress loses $444.75. The historical-points control earns $174.69 on nine orders ($19.41/order), six profitable, and $156.69 under two-cent stress. Both control periods are positive, but nine orders in one reused month do not establish reliability. The role adjustment is not promoted and no return-selected parameter correction was made.", "", "Conditional point means use older points per minute times projected conditional minutes. A negative-binomial distribution uses the registered Fano estimate, with Poisson as the unit-Fano limit. The control uses the same playing probability and history membership, with older point-total mean/variance instead of current role projection. Expected team minutes use probability-weighted 48-minute conditional caps. There is no current realized lineup/minute feature, and returning/newly traded players without recent role evidence are not assigned a known zero role.", "", "The no-play rule matters: fifteen admitted contracts have fractional settlement values for players without observed entry. All are retained, rather than relabeled as zero-point No wins. Side-specific lower expected payouts cover arbitrary no-play fair prices between zero and one, conditional on the estimated probabilities. NO is not one minus the YES lower bound. No executed baseline order in this sample has a fractional payout, so the audit does not claim observed execution of a fractional-settlement position.", "", "One game-wide first eligible minute is fixed at least one minute after the one-hour pregame decision. The model may select only the highest five-cent net lower-bound edge among contracts actually quoted then; it does not search later prices. Exposure is capped at $100 for the entire game, from $10,000 initial cash, with at most 100 units. Positive candle volume does not prove 100-unit executable depth or queue position. Generic fees and one/two-cent price stress are modeled.", "", "Independent audits re-decode original point rows, reconstruct roles and latest eligible history, solve conditional caps with an active-set method, and compare discrete tails with independent special functions. Current terms are not authenticated January rule vintages; original public delivery, statistical model error, broader player/season validation and cancellation risk remain limitations. A modeled payout lower bound is not a live profit guarantee."]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
