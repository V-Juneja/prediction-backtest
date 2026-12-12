"""Joint polling results with explicit dependence, source and sizing limitations."""

import json

from scripts.extract_archived_538_polls import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    audit = json.loads((OUT / "contract_audit.json").read_text())
    cal = json.loads((OUT / "calibration.json").read_text())
    metrics = []
    lines = [
        "# Joint national/state polling proxy (#73)",
        "",
        "Joint Gaussian popular-vote margins use older-cycle house errors, correlated polling errors and previous-election state leans. This is not an Electoral College presidency-winner model.",
        "",
        "| Model | Trades | Profitable | Net after fees | Net/trade | Mean cost/trade | +2¢ net | +2¢ trades |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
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
            "distinct_jurisdictions": len({t["tickers"].split("-")[0] for t in rows}),
            "correlated_election_clusters": 1,
        }
        metrics.append(m)
        avg = f"${m['mean_net_per_trade']:.2f}" if n else "n.a."
        cost = f"${m['mean_cost_per_trade']:.2f}" if n else "n.a."
        lines.append(
            f"| {r['model']} | {n} | {m['wins']} | ${r['net']:.2f} | {avg} | {cost} | ${stress['net']:.2f} | {stress['trades']} |"
        )
    lines += [
        "",
        f"All {audit['catalog_contracts']} targeted contracts were audited. {audit['admitted_contracts']} across {audit['jurisdictions']} jurisdictions are admitted. Exclusions: {audit['rejection_counts']}. Every admitted fixed hourly price window was collected.",
        "",
        "All orders share one $100 election exposure cap with a $10,000 cash-funded account and at most 100 contracts/order. One highest-edge candidate per day, at most one candidate per jurisdiction, first eligible delayed hourly close only. Capital-rejected candidates are not retried. Stress reruns that same candidate list under the budget, so integer sizing can change the executed trade count. These dollar averages depend on sizing and do not establish executable depth or capacity.",
        "",
        "The correlated model buys Wisconsin Republican YES (100 contracts), national Democratic popular-vote NO (100 contracts), and North Carolina Republican YES (13 contracts). All three profit on observed outcomes. They are one correlated 2024 election, not three independent validations. Older state price histories and #71 results had already been explored; this is not a prospective holdout. The control changes the observation-error covariance only, keeping the shared national/state prior.",
        "",
        f"Calibration uses {len(cal['state_cycle_residuals'])} state-cycle residuals across {cal['cycles']}; fitted common loading beta is {cal['beta']:.6f}. Twenty-eight joint forecasts span national plus 51 state/DC jurisdictions. The full mean/covariance and state/national joint probabilities are exported, with PSD and probability-bound checks.",
        "",
        "The 1,765 archived paired poll questions include 376 national questions. The capture is post-election (November 29). Ingestion timestamps are interpreted with a conservative following-New-York-midnight lag, but their immutability and later corrections are not authenticated. Tracking, hypothetical and invalid/missing-sample records are excluded. That assumption prevents a verified original-vintage or live-profit claim.",
        "",
        "State terms refer to the party winning the most electoral votes; national terms refer to the popular vote. Maine/Nebraska split allocations and DC's current parameter-scope ambiguity are excluded. A South Dakota Republican primary rule misspells its party name and is not repaired. Current PDFs are not authenticated 2024 rule versions. The normal/two-party margin model omits exceptional certification, contingent-election and third-party tails. Official labels are independently checked against the cached FEC workbook and never used as current forecast inputs.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
