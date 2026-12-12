"""Measured polling replay with explicit single-election dependence."""

import json

from scripts.kalshi_incumbency_poll_model import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    metrics = []
    lines = [
        "# Candidate-incumbency polling correction (#79)",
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
            "stress_trades": stress["trades"],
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
        "The candidate-incumbency model earns $66.01 on three orders ($22.00/order); the matched cycle-mean polling control earns $87.10 on two ($43.55/order). At two-cent entry stress the totals are $61.10 and $80.06. The correction underperforms its control, so no added-value claim is supported.",
        "",
        "Both models share the same sixteen verified contracts, first delayed quote timestamps, $100 election exposure cap, $10,000 cash-funded account and maximum100 contracts/order. At most one candidate per state is attempted, including budget rejections. Stress resizes integer quantities and can change order counts; all scenarios are exported.",
        "",
        "The correction fits equally weighted election-mean polling residuals across six prior elections, using 240 state-election residuals. A ridge penalty of4 shrinks the candidate-incumbency coefficient. Leave-one-cycle-out uncertainty folds use only elections before2024; they are prior-data cross-validation, not prequential forecasts inside each held historical cycle. States do not count as independent election samples.",
        "",
        "2024 has candidate-incumbency flag0: neither candidate is the sitting president. This is an open-race conditional-bias/uncertainty comparison, not direct validation of betting on an incumbent candidate. The six earlier flags come from the published2022 model PDF; the current flag is supported by a pre-election archive capture with one-hour availability lag.",
        "",
        "The 2024 polling and quote histories were previously explored. Daily report receipts are assumed at following New York midnight; sample weights are equal because sample sizes are absent. Earlier house corrections use strictly older elections. All trades share one correlated election; copied orders or controls are never pooled across experiments. Original receipts, rule versions, generic fees and executable candle depth remain unverified.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
