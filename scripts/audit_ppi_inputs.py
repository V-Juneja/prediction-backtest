"""Require explicit headline PPI definitions and first-release source agreement."""

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal

from pp.data.store import RawStore
from scripts.extract_ppi_headlines import DATA
from scripts.kalshi_ppi_model import OUT, decision, holidays

SECONDARY = "The Underlying is the month-over-month percentage change in the U.S. Producer Price Index for final demand. This market will use the headline figure, including food and energy, and not Core PPI or PPI excluding food, energy, and trade services."


def catalog():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_unresolved_catalog_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            if market["ticker"].startswith("KXUSPPI-"):
                markets[market["ticker"]] = market
    return markets, hashes


def parse(m):
    rule = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If US PPI MoM for ([A-Za-z]+) (20\d{2}) is (?:strictly )?above (-?\d+(?:\.\d+)?)\s*, then the market resolves to Yes\.",
        rule,
    )
    if not match:
        raise ValueError("unsupported_explicit_primary_rule")
    if " ".join(m.get("rules_secondary", "").split()) != SECONDARY:
        raise ValueError("missing_explicit_headline_final_demand_definition")
    target = datetime.strptime(match[1] + " " + match[2], "%B %Y").strftime("%Y-%m")
    event = m["event_ticker"]
    if not m["ticker"].startswith(event + "-"):
        raise ValueError("ticker_event_mismatch")
    release_date = datetime.strptime(event.split("-")[1], "%y%b%d").date().isoformat()
    threshold = Decimal(match[3])
    if threshold * 10 != (threshold * 10).to_integral_value():
        raise ValueError("unsupported_threshold_precision")
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
    ):
        raise ValueError("nonbinary_or_unresolved")
    if m.get("floor_strike") is not None and Decimal(str(m["floor_strike"])) != threshold:
        raise ValueError("metadata_threshold_conflict")
    label = Decimal(str(m.get("expiration_value")).removesuffix("%"))
    if not label.is_finite():
        raise ValueError("invalid_numeric_settlement")
    return {
        "ticker": m["ticker"],
        "event": event,
        "target": target,
        "release_date": release_date,
        "threshold": str(threshold),
        "metadata_label": str(label),
    }


def prepare(markets, data):
    releases = {r["target"]: r for r in data["first_releases"]["PPIFIS"]}
    groups, rejected = defaultdict(list), []
    calendar = holidays()
    for ticker, market in sorted(markets.items()):
        try:
            row = parse(market)
            release = releases.get(row["target"])
            if not release or not release["change"] or release["change"]["headline"] is None:
                raise ValueError("missing_or_ambiguous_first_release")
            if release["vintage"] != row["release_date"]:
                raise ValueError("contract_source_release_date_mismatch")
            actual = Decimal(release["change"]["headline"])
            if actual != Decimal(row["metadata_label"]) or (actual > Decimal(row["threshold"])) != (
                market["result"] == "yes"
            ):
                raise ValueError("first_release_settlement_conflict")
            cutoff = decision(row["release_date"], calendar)
            if cutoff is None:
                raise ValueError("holiday_decision")
            row.update(decision=cutoff, actual=str(actual), release_available=release["available"])
            groups[row["target"]].append(row)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    events = []
    for target, contracts in sorted(groups.items()):
        if len({c["event"] for c in contracts}) != 1:
            raise ValueError("Duplicate target event")
        first = contracts[0]
        events.append(
            {k: first[k] for k in ("target", "event", "decision", "release_date")}
            | {"contracts": contracts}
        )
    return events, rejected


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    markets, hashes = catalog()
    events, rejected = prepare(markets, json.loads(DATA.read_text()))
    result = {
        "events": events,
        "catalog_contracts": len(markets),
        "admitted_events": len(events),
        "admitted_contracts": sum(len(e["contracts"]) for e in events),
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "scope": "Explicit headline rules plus first-release numerical agreement; current ECONSTAT terms are not authenticated historical rule versions",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "catalog_contracts",
                    "admitted_events",
                    "admitted_contracts",
                    "rejection_counts",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
