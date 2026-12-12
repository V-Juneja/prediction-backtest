"""Closed-form boundary audit independent of the scenario enumerator."""

import json
from decimal import Decimal
from pathlib import Path

from pp.data.store import RawStore

OUT = Path("reports/kalshi/range_replication_v2")


def main():
    selection = json.loads((OUT / "selection_manifest.json").read_text())
    markets = json.loads((OUT / "selected_markets.json").read_text())
    relations = json.loads((OUT / "relations.json").read_text())
    pages = {
        meta["compact_page_sha256"]: json.loads(payload)["markets"]
        for payload, meta in RawStore().iter_records("kalshi_range_replication_minute_v2")
        if meta.get("kind") == "markets"
    }
    for ticker, m in markets.items():
        pointer = selection["compact_provenance"][ticker]
        if pages[pointer["page_sha256"]][pointer["row_index"]] != m:
            raise ValueError("Selected metadata differs from original compact page")
    checked = 0
    for relation in relations:
        r, a, b = [markets[t] for t in relation["tickers"]]
        lo, hi = Decimal(str(r["floor_strike"])), Decimal(str(r["cap_strike"]))
        lower, upper = Decimal(str(a["floor_strike"])), Decimal(str(b["floor_strike"]))
        if not (
            a["strike_type"] == b["strike_type"] == "greater"
            and r["strike_type"] == "between"
            and lower <= lo <= hi <= upper
        ):
            raise ValueError("Unsupported symbolic ordering")
        # Inclusive range and strictly-greater thresholds: a subcent lower gap
        # makes the range-YES bundle pay zero there. At an exact lower strike,
        # its guarantee is one but the reverse bundle pays only one at lo.
        expected_yes = int(lower == lo and upper == hi)
        expected_no = 2 if lower < lo else 1
        if relation["certificates"]["range_yes"]["minimum_payout"] != expected_yes:
            raise ValueError("Unsafe range-YES certificate")
        if relation["certificates"]["range_no"]["minimum_payout"] != expected_no:
            raise ValueError("Wrong reverse-bundle certificate")
        for name, minimum in [("range_yes", expected_yes), ("range_no", expected_no)]:
            fallback = relation["certificates"][name]["cases"][-1]
            if fallback["price"] != "no_data_all_NO" or fallback["payout"] < minimum:
                raise ValueError("Missing-data fallback not covered")
        checked += 1
    report = {
        "status": "passed",
        "relations_checked": checked,
        "metadata_pointers_checked": len(markets),
        "method": "Closed-form strike-order inequalities, independent of enumerated scenario values; immutable raw pointers also reconciled",
        "scope": "Definition-conditional payoff minima, not original rule-version authenticity or fill proof",
    }
    (OUT / "certificate_verification.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report))


if __name__ == "__main__":
    main()
