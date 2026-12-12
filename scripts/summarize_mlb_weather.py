"""Describe the conditional Chicago subset without claiming incremental alpha."""

import json

from scripts.extract_mlb_weather_inputs import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    later = set(json.loads((OUT / "manifest.json").read_text())["later_event_ids"])
    metrics = []
    lines = ["# Chicago outdoor baseball weather (#63)", "", "Exploratory conditional subset, with an identically trained weather-free control. Fixed models use 482 games from 2023–2025. Exact original-start and named-team checks admit 150 of 161 forecast candidates in 2026; all 150 fixed entry windows were collected. No independently recorded forecast receipt times or full historical order books are available.", "", "| Model | Period | Orders | Wins | Net | Net/order | +2-cent net |", "|---|---|---:|---:|---:|---:|---:|"]
    for result in results:
        if result["slippage"] != 0:
            continue
        group = [r for r in trades if r["strategy"] == result["model"] and r["split"] == result["split"]]
        stress = next(r for r in results if r["model"] == result["model"] and r["split"] == result["split"] and r["slippage"] == 0.02)
        scored = [r for r in predictions if r["model"] == result["model"] and ((r["event"] in later) == (result["split"] == "later_evaluation"))]
        metric = {"model": result["model"], "split": result["split"], "trades": len(group), "wins": sum(r["net"] > 0 for r in group), "net": result["net"], "mean_net_per_trade": result["net"] / len(group) if group else None, "stress_net": stress["net"], "stress_trades": stress["trades"], "scored_games": len(scored), "forecast_brier": sum((r["p"] - r["outcome"]) ** 2 for r in scored) / len(scored) if scored else None, "market_brier": sum(((r["bid"] + r["ask"]) / 2 - r["outcome"]) ** 2 for r in scored) / len(scored) if scored else None}
        metrics.append(metric)
        avg = f"${metric['mean_net_per_trade']:.2f}" if group else "n.a."
        lines.append(f"| {metric['model']} | {metric['split']} | {len(group)} | {metric['wins']} | ${metric['net']:.2f} | {avg} | ${metric['stress_net']:.2f} |")
    lines += ["", "Weather does not establish an incremental advantage: its pooled net is $147.43 across 65 orders, versus $413.31 across 40 for the weather-free control. Weather loses $165.27 in the earlier slice and earns $312.70 later. The control is positive in both slices. Later weather exceeds control net by only $5.25, while control does better under two-cent stress. No parameter search or revision was made after seeing these results.", "", "Elo uses only results after an assumed 48-hour delay, anchored after the latest recorded game/resumption/rescheduling date, with annual carry and fixed K. Logistic models use the same past-season membership and fixed C=1; weather adds airport temperature, dewpoint and wind vectors with park interactions. The independent verifier checks delayed ratings, first-order optimality and all 322 forecast probabilities. Separate source-membership and raw quote audits cover preserved inputs and simulated entries; they do not certify original publication or actual fills.", "", "These are two Chicago parks and a single evaluation season. KMDW is an airport proxy, and six-hour MOS delivery is assumed. Retrospective schedules must match contractual original starts exactly. Eleven weather candidates lack a qualified matching contract; exceptional or nonbinary settlements are not modeled. Selection on unambiguous completed schedules limits generalization to cancelled, postponed or suspended games. Cancellation/fair-price risk is not proven absent at entry. This is not an unconditional production strategy estimate.", "", "Simulation uses the unchanged cash engine, $10,000 initial cash, $100 event exposure and at most 100 units. The first valid hourly quote at least one hour after decision is used, without searching later quotes for a better edge. Modeled fees, hourly displayed prices and extra one/two-cent entry stress do not establish live execution capacity or a true mark-to-market Sharpe ratio."]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
