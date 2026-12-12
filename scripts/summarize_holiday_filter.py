"""Report holiday avoidance as an exposure filter, not an independent edge."""

import json
from pathlib import Path

OUT = Path("reports/kalshi/holiday_filter_v1")


def main():
    results = json.loads((OUT / "results.json").read_text())
    excluded = json.loads((OUT / "excluded_signals.json").read_text())
    manifest = json.loads((OUT / "manifest.json").read_text())
    lines = [
        "# Holiday-avoidance overlay (#54)",
        "",
        manifest["scope"],
        "",
        "| Fixed signal cohort | Period | Control bets/net | Filter bets/net | Change in net | Filter net with +2¢ |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for base in results:
        if base["slippage"] != 0 or not base["model"].endswith(":unfiltered_control"):
            continue
        filtered_name = base["model"].rsplit(":", 1)[0] + ":avoid_holiday_and_prior_weekday"
        filtered = next(
            r
            for r in results
            if r["model"] == filtered_name and r["split"] == base["split"] and r["slippage"] == 0
        )
        stress = next(
            r
            for r in results
            if r["model"] == filtered_name and r["split"] == base["split"] and r["slippage"] == 0.02
        )
        cohort = base["model"].rsplit(":", 1)[0]
        lines.append(
            f"| {cohort} | {base['split']} | {base['trades']} / ${base['net']:.2f} | {filtered['trades']} / ${filtered['net']:.2f} | ${filtered['net'] - base['net']:.2f} | ${stress['net']:.2f} |"
        )
    lines += [
        "",
        f"The fixed filter removed {len(excluded)} signals across the registered cohorts. It worsens both weather results, including removal of a $93.60 winning low-temperature trade. It improves the unemployment later slice by removing two losing entries, while also removing a profitable earlier entry. CPI remains negative. These mixed, sparse effects do not establish a general holiday advantage.",
        "",
        "The original unemployment rule is not retroactively changed to the better-looking six-bet filtered variant. All cohorts and dates were already explored, and the holiday overlay is another dependent exploratory comparison.",
        "",
        "Source: "
        + manifest["calendar_source_url"]
        + ". The adapter uses nationwide observed federal employee holidays, excludes DC-only Inauguration Day, correctly maps the prior-year December observance of New Year, and skips the preceding Monday-Friday nonholiday date. This calendar is not a Kalshi closure calendar and does not prove thin books or execution quality.",
        "",
        "Skipped orders are dropped, not delayed or replaced. Both policies preserve original entry and settlement timestamps, use generic fees and up to 100 contracts/$100 event cost on a $10,000 account. The replay reconstructs already exported baseline fills; it cannot recover signals absent from the original cohort.",
        "",
        "| Removed date (New York) | Cohort | Event |",
        "|---|---|---|",
    ]
    lines += [f"| {r['local_date']} | {r['base_strategy']} | {r['event']} |" for r in excluded]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print("Summarized", len(excluded), "excluded signals")


if __name__ == "__main__":
    main()
