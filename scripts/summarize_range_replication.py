"""Separate payoff certificates, available price coverage and actual signals."""

import json
from pathlib import Path

OUT = Path("reports/kalshi/range_replication_v2")


def main():
    manifest = json.loads((OUT / "manifest.json").read_text())
    checks = json.loads((OUT / "quote_checks.json").read_text())
    results = json.loads((OUT / "results.json").read_text())
    proof = json.loads((OUT / "certificate_verification.json").read_text())
    closest = (
        min(checks, key=lambda r: r["buffered_cost"] - r["minimum_payout"]) if checks else None
    )
    lines = [
        "# Boundary-safe range/threshold screen (#6)",
        "",
        manifest["scope"],
        "",
        f"Selected relations: {manifest['relations']}; metadata contracts: {manifest['selection']['selected_contracts']}; independently verified certificates: {proof['relations_checked']}.",
        "",
        f"The scenario checker rejects {manifest['checks'].get('zero_minimum_payout_rejected', 0)} range-YES recipes because they can pay zero in a subcent boundary gap. Reverse bundles have a two-dollar minimum across every nonnegative real-price interval and the common all-NO missing-data state, conditional on the matched contract rules.",
        "",
        f"Eligible common minute quote checks: {len(checks)}. Qualifying cost-buffered signals: {manifest['qualifying_signals']}.",
    ]
    if closest:
        lines += [
            "",
            f"Closest observed bundle: {closest['relation']} at {closest['entry']}; minimum payout ${closest['minimum_payout']:.2f}, modeled acquisition plus generic fees ${closest['modeled_unit_cost']:.4f}, with three one-cent leg buffers ${closest['buffered_cost']:.4f}.",
        ]
    else:
        lines += [
            "",
            "No three-leg minute close satisfied the registered synchronized-quote filters. This is insufficient eligible price coverage, not proof that no arbitrage ever existed. Trade prints and candle extremes are not substituted for executable asks.",
        ]
    if checks:
        lines += [
            "",
            "Unbuffered fee-rounding sensitivity (observations, not executed trades):",
            "",
            "| Units per leg | Observations below minimum payout | Best unit cost |",
            "|---|---:|---:|",
        ]
        for n in (1, 10, 50, 100):
            costs = [row["fee_rounding_cost_per_unit"][str(n)] for row in checks]
            positive = sum(
                cost < row["minimum_payout"] - 1e-10
                for cost, row in zip(costs, checks, strict=True)
            )
            lines.append(f"| {n} | {positive} | ${min(costs):.4f} |")
        lines += [
            "",
            "These observations overlap in relation and time. No unbuffered policy is backtested or treated as proven profit. Displayed size, atomic fills and original fees remain unverified.",
        ]
    lines += ["", "| Rule | Trades | Net | Net with +2¢/leg |", "|---|---:|---:|---:|"]
    for result in results:
        if result["slippage"] != 0:
            continue
        stress = next(r for r in results if r["model"] == result["model"] and r["slippage"] == 0.02)
        lines.append(
            f"| {result['model']} | {result['trades']} | ${result['net']:.2f} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        "The sample fixes October 5, 2026 local settlement hours 00/06/12/18 and twenty ranges nearest each listed ladder median. Ranking strikes does not use eventual prices or outcomes; recorded labels are checked only for definition consistency. Both series must match the BRTI sixty-second source template, named close, secondary rules, and all registered definition fields. Original rule versions remain unverified.",
        "",
        "The original v1 request window ended at the actual opening time and returned only empty candles; that probe is preserved in ../range_replication_empty_window_v1. V2 changes only sampling to one-minute closes within the final trading hour. A parameter-specific cache prevents the empty hourly requests from satisfying corrected requests, and unregistered windows are excluded from pricing.",
        "",
        "A finite-boundary scenario enumerator uses Decimal arithmetic, including each exact boundary, every open interval and a no-data state. A separate closed-form inequality checker confirms the certificate minima and reconciles all selected metadata to immutable compact raw-page pointers. A cent-rounded settlement is never presumed from two-decimal metadata.",
        "",
        "Even a mathematically positive screen would require simultaneous multi-leg fills and verified depth/fees. Shared underlying-time exposure is capped at $100 on a $10,000 cash-funded account, with at most 100 equal units per leg. Candle closes/volume do not prove executable quantity or atomic fills.",
        "",
        "Official current terms: https://assets.kalshi.com/contract_terms/BTC.pdf. They identify the same BRTI sixty-second average and inclusive range semantics, but the current document does not authenticate the rules as of the historical trade time.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
