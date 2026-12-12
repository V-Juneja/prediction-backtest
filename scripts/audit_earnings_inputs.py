"""Inventory exact GAAP earnings catalogs and local feature provenance."""

import csv
import io
import json
from collections import Counter
from pathlib import Path

from pp.data.sources.kalshi import BASE
from pp.data.store import RawStore

OUT = Path("reports/kalshi/earnings_feasibility_v1")


def main():
    records = list(RawStore().iter_records("kalshi_earnings_discovery_v1"))
    panels = [(json.loads(p), m) for p, m in records if m.get("kind") == "selected_series"]
    if len(panels) != 1:
        raise ValueError("Exactly one immutable series cohort required")
    series, panel_meta = panels[0]
    names = {s["ticker"] for s in series}
    if len(names) != 182 or len(series) != 182:
        raise ValueError("Frozen 182-series cohort changed")
    cache = {(m["url"], json.dumps(m["params"], sort_keys=True)): (json.loads(p), m) for p, m in records if m.get("kind") == "markets"}
    coverage, markets = [], {}
    for name in sorted(names):
        for endpoint in ("/markets", "/historical/markets"):
            key = BASE + endpoint, json.dumps({"series_ticker": name, "limit": 1000}, sort_keys=True)
            if key not in cache:
                coverage.append({"series": name, "endpoint": endpoint, "collected": False, "complete": False})
                continue
            doc, meta = cache[key]
            if not isinstance(doc.get("markets"), list):
                raise ValueError("Invalid market array")
            coverage.append({"series": name, "endpoint": endpoint, "collected": True, "complete": not bool(doc.get("cursor")), "rows": len(doc["markets"]), "source_sha256": meta["sha256"]})
            for market in doc["markets"]:
                ticker = market["ticker"]
                if ticker.split("-")[0] != name:
                    raise ValueError("Returned prefix mismatch")
                if ticker in markets and markets[ticker] != market:
                    raise ValueError("Conflicting immutable market copies")
                markets[ticker] = market
    local = list(RawStore().iter_records("local_earnings_inputs_v1"))
    feature_files = [(p, m) for p, m in local if m.get("filename") == "fundamental_update_features.csv"]
    if len(feature_files) != 1:
        raise ValueError("One frozen local feature file required")
    payload, feature_meta = feature_files[0]
    reader = csv.DictReader(io.StringIO(payload.decode()))
    fields = reader.fieldnames
    features = list(reader)
    if fields != ["symbol", "available_at", "sue", "book_per_share"]:
        raise ValueError("Local feature schema changed; review forecast provenance")
    events = sorted({m["event_ticker"] for m in markets.values()})
    result = {"complete": all(r["complete"] for r in coverage), "series": len(names), "coverage": coverage, "contracts": len(markets), "events": events, "status_counts": dict(Counter(m["status"] for m in markets.values())), "series_cohort_sha256": panel_meta["sha256"], "local_feature_sha256": feature_meta["sha256"], "local_feature_rows": len(features), "local_feature_symbols": len({r["symbol"] for r in features}), "local_feature_fields": fields, "qualified_pre_release_consensus_rows": 0, "profit_per_trade": None}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "audit.json").write_text(json.dumps(result, indent=2) + "\n")
    (OUT / "REPORT.md").write_text(
        "# Earnings input feasibility (#81, #82)\n\n"
        f"Frozen saved-directory cohort: {len(names)} series (91 EPS and 91 revenue). Queried current and historical catalogs without a settlement-status filter. Collection complete: {result['complete']}. Currently preserved: {len(markets)} unique contracts across {len(events)} events; statuses {result['status_counts']}. Missing or unexhausted endpoints remain explicit in audit.json. This is bounded directory coverage, not every historical earnings contract.\n\n"
        "Series selection matches GAAP EPS, earnings per share or total revenue titles; earnings-call word mentions are different payoffs and excluded. The initial misspelled NVDA revenue query is retained in raw provenance but excluded from cohort accounting; the selected directory supplies the correct KXNVDAREV ticker.\n\n"
        f"The local stock project supplied {len(features)} filing-state feature rows across {result['local_feature_symbols']} symbols. Its fields are symbol, available_at, sue and book_per_share. The preserved generator computes standardized year-over-year reported diluted-EPS differences from SEC filing histories. It is not an analyst-consensus surprise or a pre-release estimate. Filing-day availability is not the original earnings announcement time.\n\n"
        "The contracts inspected explicitly reference GAAP diluted EPS. Adjusted/non-GAAP analyst estimates cannot be substituted without an independently dated, auditable reconciliation. SEC reported facts provide possible label history, not the missing pre-release consensus or its older first-report error distribution. First-reported EPS also needs separate qualification against later amendments, split adjustments and contractual rounding.\n\n"
        "No qualified pre-release consensus panel was established by this local audit. #82 additionally requires joint revenue/EPS forecast errors; separate marginals do not establish their dependence. No fitted model, entry-quote collection or trading PnL is claimed. Both IDs remain unsupported with these inputs.\n"
    )
    print(json.dumps({k: v for k, v in result.items() if k not in ("coverage", "events")}))


if __name__ == "__main__":
    main()
