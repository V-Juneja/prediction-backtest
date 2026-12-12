"""Report restricted union observations and exceptions without arbitrage claims."""

import json

from scripts.kalshi_series_union import OUT


def main():
    manifest = json.loads((OUT / "manifest.json").read_text())
    rows = json.loads((OUT / "quote_checks.json").read_text())
    results = json.loads((OUT / "results.json").read_text())
    lines = [
        "# Exact-score union diagnostic (#13)",
        "",
        manifest["scope"],
        "",
        f"Matched relations: {manifest['relations']}. Common-hour direction checks: {len(rows)}. Single-unit-fee plus five-cent-buffer qualifying checks: {sum(r['qualifies_conditional'] for r in rows)}.",
        "",
        "| Direction | Checks | Closest cost after single-unit fees | Normal minimum payout |",
        "|---|---:|---:|---:|",
    ]
    for name, minimum in [("winner_yes_scores_no", 4), ("winner_no_scores_yes", 1)]:
        selected = [r for r in rows if r["direction"] == name]
        cost = f"${min(r['single_unit_cost'] for r in selected):.4f}" if selected else "n.a."
        lines.append(f"| {name} | {len(selected)} | {cost} | ${minimum} |")
    lines += [
        "",
        "| Policy | Trades | Net after fees | Net with +2¢ per leg |",
        "|---|---:|---:|---:|",
    ]
    for r in results:
        if r["slippage"] == 0:
            stress = next(x for x in results if x["model"] == r["model"] and x["slippage"] == 0.02)
            lines.append(
                f"| {r['model']} | {r['trades']} | ${r['net']:.2f} | ${stress['net']:.2f} |"
            )
    lines += [
        "",
        "Normal completion makes the four exact winning scores mutually exclusive. Winner YES plus four score NOs pays $4; the reverse bundle pays $1. This is a restricted disjoint union, not a test of all overlapping-OR event types.",
        "",
        "Strict policy abstains because truncated official winners can have no listed 4-x exact score, while cancellation/void settlements can use independently determined fractional payouts. Normal-state minima therefore are not universal contractual guarantees. Current terms are cached with raw hashes, but original historical versions are unverified.",
        "",
        "The conditional diagnostic uses single-unit rounded generic fees plus a one-cent-per-leg execution buffer. All five leg prices must be eligible at the same hourly close and inside their shared lifetime. Five simultaneous fills and quantity are not established. Both directions and both team relations share the $100 open-cash cap per series; account starts at $10,000, with up to 100 equal-unit bundles per order.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(lines[4])


if __name__ == "__main__":
    main()
