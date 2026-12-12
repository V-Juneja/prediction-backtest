"""Certify the scoped state-party contracts against exact rules and FEC outcomes."""

import json
import re
from collections import Counter
from pathlib import Path

from pp.data.store import RawStore
from scripts.collect_electoral_vote_reports import OUT
from scripts.kalshi_poll_model import STATES

FEC = Path("data/derived/poll_aggregation_v1/fec_2024.json")


def catalog():
    markets, hashes = {}, []
    for p, m in RawStore().iter_records("kalshi_presidential_catalog_v1"):
        hashes.append(m["sha256"])
        for row in json.loads(p)["markets"]:
            if any(row["ticker"].startswith("PRESPARTY" + s + "-") for s in STATES):
                markets[row["ticker"]] = row
    return markets, hashes


def parse(m, results):
    match = re.fullmatch(
        r"If (Kamala Harris|Donald Trump) or another representative of the (Democratic|Republican) party wins ([A-Za-z ]+) in the 2024 presidential election, then the market resolves to Yes\.",
        " ".join(m.get("rules_primary", "").split()),
    )
    if not match:
        raise ValueError("unsupported_explicit_state_party_rule")
    name, party, state_name = match.groups()
    state = next((s for s, label in STATES.items() if label == state_name), None)
    if state is None or name != ("Kamala Harris" if party == "Democratic" else "Donald Trump"):
        raise ValueError("candidate_party_state_mismatch")
    suffix = "D" if party == "Democratic" else "R"
    if (
        m["ticker"] != "PRESPARTY" + state + "-24-" + suffix
        or m["event_ticker"] != "PRESPARTY" + state + "-24"
    ):
        raise ValueError("ticker_rule_linkage_mismatch")
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
    ):
        raise ValueError("nonbinary_or_unresolved")
    allocation = results[state]
    if allocation[party] not in (0, allocation["total"]):
        raise ValueError("split_electoral_allocation_not_supported")
    expected = allocation[party] == allocation["total"]
    if expected != (m["result"] == "yes") or float(m["settlement_value_dollars"]) != float(
        expected
    ):
        raise ValueError("official_outcome_settlement_conflict")
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "state": state,
        "party": party,
        "official_win": expected,
    }


def main():
    markets, hashes = catalog()
    results = json.loads(FEC.read_text())
    contracts, rejected = [], []
    for ticker, m in sorted(markets.items()):
        try:
            contracts.append(parse(m, results["states"]))
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    result = {
        "catalog_contracts": len(markets),
        "admitted_contracts": len(contracts),
        "states": len({c["state"] for c in contracts}),
        "contracts": contracts,
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "fec_source_sha256": results["source_sha256"],
        "scope": "Explicit state-party rule and observed official electoral allocation agreement; historical rule receipt/authentication and exceptional alternative outcomes unverified",
    }
    (OUT / "contract_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in ("catalog_contracts", "admitted_contracts", "states", "rejection_counts")
            }
        )
    )


if __name__ == "__main__":
    main()
