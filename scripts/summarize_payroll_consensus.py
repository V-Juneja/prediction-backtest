"""Small-sample payroll consensus comparison, preserving stale-source limits."""

import json

from scripts.extract_payroll_consensus import OUT


def main():
    results = json.loads((OUT / "results.json").read_text())
    trades = json.loads((OUT / "trades.json").read_text())
    metrics = []
    lines = [
        "# Payroll consensus empirical-error proxy (#43)",
        "",
        "Three 2026 report events, forty-five rule-admitted contracts, and forty-four earlier first-print-matched forecast errors. Reconstructed older forecast exports and Git publication times remain source-availability proxies.",
        "",
        "| Model | Period | Orders | Wins | Net | Net/order | +2-cent net |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for result in results:
        if result["slippage"] != 0:
            continue
        rows = [
            r for r in trades if r["strategy"] == result["model"] and r["split"] == result["split"]
        ]
        stress = next(
            r
            for r in results
            if r["model"] == result["model"]
            and r["split"] == result["split"]
            and r["slippage"] == 0.02
        )
        n = len(rows)
        metric = {
            "model": result["model"],
            "split": result["split"],
            "trades": n,
            "wins": sum(r["net"] > 0 for r in rows),
            "net": result["net"],
            "mean_net_per_trade": sum(r["net"] for r in rows) / n if n else None,
            "stress_net": stress["net"],
            "stress_trades": stress["trades"],
        }
        metrics.append(metric)
        avg = f"${metric['mean_net_per_trade']:.2f}" if n else "n.a."
        lines.append(
            f"| {result['model']} | {result['split']} | {n} | {metric['wins']} | ${result['net']:.2f} | {avg} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "Across the full three-event sample, consensus earns $36.75 on three orders ($12.25/order), with one profitable order. The previous-independent-first-print control loses $66.36 on three orders. Consensus earns $47.38 in the two earlier events, then loses $10.63 on the later event. Two-cent stress reduces the consensus total to $30.75. Three trades do not establish reliable profitability or a stable advantage.",
        "",
        "Current forecasts use three SHA-pinned calendar versions published before the frozen cutoff. Historical calibration uses corrected 2020-2023 forum exports, with assumed availability October 3, 2023, and dated ALFRED PAYEMS first prints. One May 2020 actual-value conflict is excluded before price collection. The latest calibration target is August 2023: there is a 37-39 month gap to the current targets. Missing 2024-2025 forecasts were not invented. Older original forecast edits, attachment versions and forecaster membership remain unverified.",
        "",
        "PAYROLLS terms use the payroll change documented at 10 a.m. ET, so a correction before expiration can matter. This experiment admits only normal observed outcomes matching reconstructed first prints; it does not prove universal first-print payoff equivalence. Current series metadata points to a PPI URL, while the primary rule and PAYROLLS PDF explicitly specify the BLS Employment Situation payroll change. Current PDFs are not authenticated historical rules.",
        "",
        "Positions are cash funded from $10,000, with $100 committed per report and at most 100 contracts/order. Entry is the first eligible quote in the fixed one-to-six-hour delay window, with five cents modeled net edge; later prices are not searched for a better entry. All forty-five windows were collected. Candle prices, original receipts and generic historical fees remain limitations. No forecaster-dispersion strategy53 claim follows from a single consensus value.",
    ]
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
