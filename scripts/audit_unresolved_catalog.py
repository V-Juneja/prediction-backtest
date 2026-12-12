"""Describe new catalog coverage without upgrading missing-input strategies."""

import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/unresolved_catalog_v1")


def main():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_unresolved_catalog_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            ticker = market["ticker"]
            if ticker in markets and markets[ticker] != market:
                raise ValueError("Conflicting repeated market metadata")
            markets[ticker] = market
    groups = defaultdict(list)
    anomalies = []
    for ticker, market in sorted(markets.items()):
        prefix = ticker.split("-")[0]
        if not prefix or not ticker.startswith(market["event_ticker"] + "-"):
            anomalies.append(
                {
                    "ticker": ticker,
                    "event": market["event_ticker"],
                    "reason": "malformed_ticker_event_linkage",
                    "action": "preserve_without_inferred_repair",
                }
            )
        groups[prefix].append(market)
    summary = [
        {
            "series": prefix,
            "contracts": len(rows),
            "events": sorted({r["event_ticker"] for r in rows}),
            "rule_examples": [
                {
                    k: rows[0].get(k)
                    for k in ("ticker", "rules_primary", "rules_secondary", "expiration_value")
                }
            ],
        }
        for prefix, rows in sorted(groups.items())
    ]
    coverage = json.loads((OUT / "coverage.json").read_text())
    result = {
        "unique_contracts": len(markets),
        "queried_endpoints_exhausted": all(r["complete"] for r in coverage["queries"]),
        "groups": summary,
        "anomalies": anomalies,
        "raw_sha256": sorted(set(hashes)),
        "scope": "Targeted series query coverage, not exchange-wide completeness, quote coverage, rule certification or a backtest",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    lines = [
        "# Follow-up PPI, retail, snow and wind catalog",
        "",
        result["scope"],
        "",
        f"{len(markets)} unique contracts; {len(anomalies)} malformed ticker/event links retained without repair. All {len(coverage['queries'])} queried endpoint traversals exhausted.",
        "",
        "| Returned prefix | Contracts | Events |",
        "|---|---:|---:|",
    ]
    lines += [
        f"| {r['series'] or '(empty; malformed)'} | {r['contracts']} | {len(r['events'])} |"
        for r in summary
    ]
    lines += [
        "",
        "PPI: four month-over-month events and seven year-over-year events. A dated publisher-input adapter is being prepared; no model or trading result is asserted. Energy and intermediate-demand inputs must be vintage-correct, because revised data cannot substitute for the information available before a release.",
        "",
        "Retail: nine events in KXUSRETAIL. First-print retail labels and timestamped card/auto/fuel inputs remain unimplemented.",
        "",
        "Snow: eight daily events, seventeen monthly events across legacy/current prefixes, plus two malformed tickers associated with one monthly event. Daily trace labels and monthly inches are different targets. An issued snowfall ensemble is still required by the original rule; rain categories do not supply it.",
        "",
        "Wind: four events across three cities, only two in NYC. These contracts measure maximum sustained speed over multiple days, not peak gusts. A gust model must not be replayed as this target without a separately justified observation/forecast mapping. There is not enough contract history here to estimate a credible stand-alone win rate.",
        "",
        "Original IDs 34, 35, 46 and 47 retain unsupported status until the source/rule/quote adapter and an actual replay pass. Catalog collection alone is not a zero-profit test or evidence of profitability.",
    ]
    (OUT / "REPORT.md").write_text("\n".join(lines) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("unique_contracts", "queried_endpoints_exhausted", "anomalies")
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
