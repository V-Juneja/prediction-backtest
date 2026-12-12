"""Measured polling replay with explicit single-election dependence."""

import json

from scripts.collect_electoral_vote_reports import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    metrics = []
    lines = [
        "# Dated state-poll aggregation proxy (#71)",
        "",
        manifest["scope"],
        "",
        "| Model | Trades | Profitable trades | Net after fees | Net/trade | Mean cost/trade | +2¢ stress net |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        if r["slippage"] != 0:
            continue
        rows = [t for t in trades if t["strategy"] == r["model"]]
        n = len(rows)
        stress = next(x for x in results if x["model"] == r["model"] and x["slippage"] == 0.02)
        m = {
            "model": r["model"],
            "split": r["split"],
            "trades": n,
            "wins": sum(t["net"] > 0 for t in rows),
            "net": r["net"],
            "mean_net_per_trade": r["net"] / n if n else None,
            "mean_cost_per_trade": sum(t["cost"] for t in rows) / n if n else None,
            "stress_net": stress["net"],
            "capital_skipped_orders": r["skipped"],
            "distinct_states": len({t["tickers"].split("-")[0] for t in rows}),
            "correlated_election_clusters": 1,
        }
        metrics.append(m)
        avg = f"${m['mean_net_per_trade']:.2f}" if n else "n.a."
        cost = f"${m['mean_cost_per_trade']:.2f}" if n else "n.a."
        lines.append(
            f"| {r['model']} | {n} | {m['wins']} | ${r['net']:.2f} | {avg} | {cost} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "All positions share a $100 committed-capital limit for the entire 2024 election, with at most 100 contracts/order and a $10,000 cash-funded account. Capital-rejected candidate counts are reported in metrics.json. At most one candidate order per state is generated, including capital-rejected orders. One strongest new candidate per day is considered at the first eligible hourly quote; no within-window price hunting occurs.",
        "",
        "Two profitable corrected-model trades are two states in one correlated election, not two independent election replications. No independent temporal trading holdout or credible stand-alone win-rate estimate is established. The quoted net/trade is descriptive of these historical positions and sizing; it is not a live expected profit or a capacity estimate.",
        "",
        "The inputs are 400 distinct rows across 65 dated daily reports. A report becomes usable at assumed following New York midnight, not fieldwork end. Tables omit sample sizes and population, so all sample weights equal one. Earlier-cycle house-effect and residual calibration uses only older elections; explicit aliases are fixed before price collection and ambiguous identities receive zero correction. Four earlier calibration cycles are not four traded validations.",
        "",
        "Sixteen exact state-party contracts across eight states agree with the FEC official electoral allocations. The calibration and 216 forecasts pass source-membership/earlier-cycle checks. Observed hourly bid/ask closes do not establish fills or depth, generic fees are a sensitivity rather than an authenticated historical schedule, and original publisher edits/rule receipts remain unverified. Source selection is the publisher's own subset of polls.",
        "",
        f"Quote diagnostics: {manifest['diagnostics']}. Quote-quality exclusions: {manifest['quote_quality']}.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
