"""Report normal-format pricing separately from full contract guarantees."""

import json
from pathlib import Path

OUT = Path("reports/kalshi/winner_qualification_v1")


def main():
    manifest = json.loads((OUT / "manifest.json").read_text())
    checks = json.loads((OUT / "quote_checks.json").read_text())
    results = json.loads((OUT / "results.json").read_text())
    exclusions = json.loads(
        Path("reports/kalshi/implication_catalog_v1/majority_control_exclusions.json").read_text()
    )
    closest = min(checks, key=lambda r: r["normal_unit_cost"]) if checks else None
    lines = [
        "# NBA winner/qualification implication (#11)",
        "",
        manifest["scope"],
        "",
        f"Matched pairs: {manifest['relations']}; common hourly quote checks: {manifest['conditional_quote_checks']}; conditional cost-buffered signals: {manifest['conditional_signals']}; strict-guarantee signals: {manifest['strict_guarantee_signals']}.",
        "",
        "The ordinary playoff implication gives a one-dollar minimum to YES conference winner plus NO NBA champion. Current TITLE terms permit eliminated contracts to remain NO after team re-entry, and also contain cancellation, shared-title and disqualification clauses. A later champion with the original conference contract settled NO makes this bundle pay zero. Its unconditional guarantee is therefore not established; original rule versions are unverified.",
        "",
    ]
    if closest:
        lines += [
            f"Closest normal-format observation: {closest['relation']} at {closest['entry']}; asks plus generic fees ${closest['normal_unit_cost']:.4f}, or ${closest['buffered_cost']:.4f} with two one-cent buffers, against a conditional $1 minimum. No observed snapshot is below $1 after fees.",
            "",
        ]
    lines += ["| Policy | Simulated trades | Net |", "|---|---:|---:|"]
    for row in results:
        if row["slippage"] == 0:
            lines.append(f"| {row['model']} | {row['trades']} | ${row['net']:.2f} |")
    lines += [
        "",
        "Pairing requires exact parsed team text, team code, explicit event season metadata and the correct conference roster. The catalog contains a Dallas Eastern-Conference listing; it is rejected rather than treated as qualification for a Dallas league title. The actual normal-playoff relation is checked but observed violations are retained, not filtered out to improve results.",
        "",
        "Quote collection covers the shared actual lifetime, stopping before either close or settlement, in fixed hourly chunks. Cash remains committed until both legs settle. All team bundles in a season share a $100 event cap on a $10,000 starting account; up to 100 units per leg, rounded generic fees and zero/one/two-cent leg stress are used. Hourly closes do not prove simultaneous fills or displayed size. Two completed seasons and related teams do not provide independent observations.",
        "",
        "The conditional screen assumes normal playoffs and excludes no actual relation violation based on its payoff; it is explicitly a diagnostic rather than an unconditional arbitrage strategy. Zero historical contradictions would not prove zero future exception risk.",
        "",
        "Current terms: https://assets.kalshi.com/contract_terms/TITLE.pdf. Series metadata identifies the NBA governing league as settlement source, and separate event metadata supplies explicit season labels. Neither authenticates the historical rule bytes.",
        "",
        "# Majority/control source audit (#12)",
        "",
        f"Queried current/historical control series {exclusions['queried_control_series']} returned {exclusions['control_series_resolved_markets']} resolved control legs. Available seat-count data includes {len(exclusions['rule_conflicts'])} markets with a November 12, 2026 amendment for early settlement and position-cohort compensation. Original rule versions and eligibility/cashflow history are needed before a valid majority/control comparison. This is a documented input/definition rejection, not a no-arbitrage backtest of all such contracts.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
