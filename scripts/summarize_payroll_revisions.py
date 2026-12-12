"""Keep one losing revision trade distinct from quote-missing report events."""

import json

from scripts.collect_payroll_revision_vintages import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    predictions = json.loads((OUT / "predictions.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    later = set(manifest["later_event_ids"])
    metrics = []
    lines = [
        "# First-report combined payroll revisions (#55)",
        "",
        manifest["scope"],
        "",
        "| Model | Period | Priced reports | Orders | Wins | Observed net | Net/order | +2-cent net |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        if result["slippage"] != 0:
            continue
        model, split = result["model"], result["split"]
        rows = [r for r in trades if r["strategy"] == model and r["split"] == split]
        priced = {
            r["event"]
            for r in predictions
            if r["model"] == model and (r["event"] in later) == (split == "later_evaluation")
        }
        stress = next(
            r
            for r in results
            if r["model"] == model and r["split"] == split and r["slippage"] == 0.02
        )
        n = len(rows)
        metric = {
            "model": model,
            "split": split,
            "priced_reports": len(priced),
            "trades": n,
            "wins": sum(r["net"] > 0 for r in rows),
            "net": result["net"] if priced else None,
            "mean_net_per_trade": sum(r["net"] for r in rows) / n if n else None,
            "stress_net": stress["net"] if priced else None,
            "stress_trades": stress["trades"],
            "coverage": "priced" if priced else "missing_eligible_quotes",
        }
        metrics.append(metric)
        net = f"${result['net']:.2f}" if priced else "n.a."
        avg = f"${metric['mean_net_per_trade']:.2f}" if n else "n.a."
        stressed = f"${stress['net']:.2f}" if priced else "n.a."
        lines.append(
            f"| {model} | {split} | {len(priced)} | {n} | {metric['wins']} | {net} | {avg} | {stressed} |"
        )
    lines += [
        "",
        "All three models select the same May 2026 release contract: buy 100 NO at 13 cents on combined revisions above -100,000 jobs. The observed revision was -16,000, so NO loses; $13 principal plus $0.80 fees produces -$13.80 net. Two-cent entry stress produces -$15.80. This is one shared outcome, not three independent trades validating separate strategies.",
        "",
        "Three report targets and fifteen combined-revision contracts were admitted after agreement among exact definitions, ALFRED vintage differences, numeric settlement metadata, and independently checked BLS release paragraphs. Six any-update-before-deadline contracts are excluded. All fifteen fixed quote windows were collected; two report events have no eligible quotes. The later evaluation therefore has no trading observation, not a measured zero-return result.",
        "",
        "Inputs comprise 144 dated PAYEMS snapshots, 142 first-observed report releases (141 reconstructed revision labels), 133 complete own-cutoff vectors, 309 raw prequential forecasts and 273 calibrated forecasts. Missing report months are never bridged. Revision labels compare two monthly changes against the immediately preceding report snapshot. Features and training labels must precede each historical decision. Ridge coefficients were independently checked with a normal-equation solve.",
        "",
        "Position rules: $10,000 cash-funded bankroll, $100 report-event committed-capital cap, maximum100 contracts/order, first eligible hourly quote in the fixed one-to-six-hour delay window, five-cent modeled net edge, hold to settlement. Original calendars/receipt times and historical rule versions remain unverified; candle prices do not establish executable depth. One losing priced report provides no evidence to promote this model.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
