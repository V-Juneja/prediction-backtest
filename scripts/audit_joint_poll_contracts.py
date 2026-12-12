"""Joint-study contract admission: majority-electoral state and national popular vote."""

import json
import re
from collections import Counter
from pathlib import Path

from pp.data.store import RawStore
from scripts.extract_archived_538_polls import OUT
from scripts.kalshi_joint_poll_model import state_names
from scripts.kalshi_poll_model import STATE_CODES

FEC = Path("data/derived/joint_poll_v1/fec_vote_totals.json")


def catalog():
    markets, hashes = {}, []
    for p, m in RawStore().iter_records("kalshi_joint_election_catalog_v1"):
        hashes.append(m["sha256"])
        for row in json.loads(p)["markets"]:
            markets[row["ticker"]] = row
    return markets, hashes


def parse(m, allocations, votes, names):
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
    ):
        raise ValueError("nonbinary_or_unresolved")
    text = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If (Kamala Harris|Donald Trump) or another representative of the (Democratic|Republican) party wins (.+) in the 2024 presidential election, then the market resolves to Yes\.",
        text,
    )
    if not match:
        raise ValueError("unsupported_explicit_rule")
    person, party, target = match.groups()
    if person != ("Kamala Harris" if party == "Democratic" else "Donald Trump"):
        raise ValueError("candidate_party_mismatch")
    suffix = "D" if party == "Democratic" else "R"
    if m["ticker"].startswith("POPVOTE-"):
        if (
            target != "the popular vote"
            or m["ticker"] != "POPVOTE-24-" + suffix
            or m["event_ticker"] != "POPVOTE-24"
        ):
            raise ValueError("national_rule_linkage_mismatch")
        jurisdiction = "US"
        expected = party == votes["popular_vote_winner_party"]
    else:
        prefix = m["ticker"].split("-")[0]
        jurisdiction = prefix.removeprefix("PRESPARTY")
        if (
            jurisdiction not in STATE_CODES
            or m["ticker"] != "PRESPARTY" + jurisdiction + "-24-" + suffix
            or m["event_ticker"] != "PRESPARTY" + jurisdiction + "-24"
        ):
            raise ValueError("state_rule_linkage_mismatch")
        if jurisdiction == "DC":
            raise ValueError("DC_current_terms_parameter_scope_ambiguous")
        if target != names[jurisdiction]:
            raise ValueError("state_name_mismatch")
        allocation = allocations[jurisdiction]
        if allocation["Democratic"] not in (0, allocation["total"]) or allocation[
            "Republican"
        ] not in (0, allocation["total"]):
            raise ValueError("split_allocation_not_popular_margin_payoff")
        expected = allocation[party] == allocation["total"]
    if expected != (m["result"] == "yes") or float(m["settlement_value_dollars"]) != float(
        expected
    ):
        raise ValueError("official_outcome_settlement_conflict")
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "jurisdiction": jurisdiction,
        "party": party,
        "official_win": expected,
    }


def main():
    markets, hashes = catalog()
    names = state_names()
    allocations = json.loads(Path("data/derived/poll_aggregation_v1/fec_2024.json").read_text())[
        "states"
    ]
    votes = json.loads(FEC.read_text())
    contracts, rejected = [], []
    for ticker, m in sorted(markets.items()):
        try:
            contracts.append(parse(m, allocations, votes, names))
        except (ValueError, TypeError, KeyError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    result = {
        "catalog_contracts": len(markets),
        "admitted_contracts": len(contracts),
        "jurisdictions": len({c["jurisdiction"] for c in contracts}),
        "contracts": contracts,
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "fec_source_sha256": votes["source_sha256"],
        "terms_sha256": [
            m["sha256"] for _, m in RawStore().iter_records("kalshi_joint_election_terms_v1")
        ],
        "scope": "Normal certified allocation/popular-vote outcomes; split states and DC parameter ambiguity excluded. Current terms do not authenticate 2024 originals or exceptional certification/third-party tails.",
    }
    (OUT / "contract_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "catalog_contracts",
                    "admitted_contracts",
                    "jurisdictions",
                    "rejection_counts",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
