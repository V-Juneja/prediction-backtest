"""Admit only combined first-report revision definitions and agreed outcomes."""

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from pp.data.store import RawStore
from scripts.collect_payroll_revision_vintages import OUT
from scripts.extract_cpi_vintages import shift
from scripts.extract_payroll_revisions import DATA

DEFINITIONS = Path("experiments/specs/payroll_revision_definitions_v1.json")
BLS = Path("data/derived/payroll_revisions_v1/bls_contract_release_checks.json")


def catalog():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_payroll_revisions_catalog_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            ticker = market["ticker"]
            if ticker in markets and markets[ticker] != market:
                raise ValueError("Conflicting revision catalog snapshots")
            markets[ticker] = market
    return markets, hashes


def month(label, year):
    return datetime.strptime(label + " " + year, "%B %Y").strftime("%Y-%m")


def parse(m, definitions):
    series = m["ticker"].split("-")[0]
    if series not in definitions:
        raise ValueError("unsupported_any_update_or_noncombined_definition")
    primary = " ".join(m.get("rules_primary", "").split())
    if series == "KXJOBREVISIONS":
        match = re.fullmatch(
            r"If the U\.S\. two-month net payroll revision published in the Bureau of Labor Statistics’ initial Employment Situation report covering ([A-Za-z]+) (20\d{2}) is above (-?[\d,]+), then the market resolves to Yes\.",
            primary,
        )
        if not match:
            raise ValueError("unsupported_primary_rule")
        target = month(match[1], match[2])
        threshold = match[3]
        reference_month = "November 2026"
    else:
        match = re.fullmatch(
            r"If the combined revision to seasonally adjusted total nonfarm payroll employment for ([A-Za-z]+) (20\d{2}) and ([A-Za-z]+) (20\d{2}) in the ([A-Za-z]+) (20\d{2}) Employment Situation Release is above (-?[\d,]+)\u3164?, then the market resolves to Yes\.",
            primary,
        )
        if not match:
            raise ValueError("unsupported_primary_rule")
        target = month(match[5], match[6])
        if (month(match[1], match[2]), month(match[3], match[4])) != (
            shift(target, -2),
            shift(target, -1),
        ):
            raise ValueError("prior_month_definition_conflict")
        threshold = match[7]
        reference_month = "April 2026"
    target_text = datetime.strptime(target, "%Y-%m").strftime("%B %Y")
    expected = definitions[series].replace(reference_month, target_text)
    if " ".join(m.get("rules_secondary", "").split()) != expected:
        raise ValueError("combined_first_report_definition_conflict")
    strike = Decimal(threshold.replace(",", ""))
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
        or m.get("strike_type") != "greater"
        or Decimal(str(m["floor_strike"])) != strike
    ):
        raise ValueError("binary_strike_metadata_conflict")
    event = m["event_ticker"]
    if not m["ticker"].startswith(event + "-"):
        raise ValueError("ticker_event_conflict")
    release_date = datetime.strptime(event.split("-")[1], "%y%b%d").date().isoformat()
    return {
        "ticker": m["ticker"],
        "event": event,
        "target": target,
        "threshold_jobs": str(strike),
        "release_date": release_date,
    }


def main():
    definitions = json.loads(DEFINITIONS.read_text())["definitions"]
    labels = {r["target"]: r for r in json.loads(DATA.read_text())["releases"]}
    official = {r["target"]: r for r in json.loads(BLS.read_text())["releases"]}
    markets, hashes = catalog()
    groups, rejected = defaultdict(list), []
    for ticker, market in sorted(markets.items()):
        try:
            row = parse(market, definitions)
            label, source = labels.get(row["target"]), official.get(row["target"])
            if label is None or label["revision_thousands"] is None or source is None:
                raise ValueError("missing_certified_first_release_revision")
            if (
                row["release_date"] != label["release_date"]
                or row["release_date"] != source["release_date"]
            ):
                raise ValueError("source_release_date_conflict")
            total = (
                source["recent_revised_change_jobs"]
                - source["recent_previous_change_jobs"]
                + source["earlier_revised_change_jobs"]
                - source["earlier_previous_change_jobs"]
            )
            actual = Decimal(label["revision_thousands"]) * 1000
            metadata = Decimal(str(market["expiration_value"]).replace(",", ""))
            if actual != total or actual != source["combined_revision_jobs"] or actual != metadata:
                raise ValueError("independent_revision_label_conflict")
            if (actual > Decimal(row["threshold_jobs"])) != (market["result"] == "yes"):
                raise ValueError("settlement_side_conflict")
            if label["decision"] is None:
                raise ValueError("holiday_decision")
            row.update(
                decision=label["decision"],
                actual_jobs=str(actual),
                release_available=label["available"],
            )
            groups[row["target"]].append(row)
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    events = []
    for target, contracts in sorted(groups.items()):
        if len({r["event"] for r in contracts}) != 1:
            raise ValueError("Duplicate report target event")
        events.append(
            {k: contracts[0][k] for k in ("target", "event", "decision", "release_date")}
            | {"contracts": contracts}
        )
    result = {
        "events": events,
        "catalog_contracts": len(markets),
        "admitted_contracts": sum(len(e["contracts"]) for e in events),
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "scope": "Exact first-report two-month revision subset; current rules and BLS web transcriptions, not authenticated original receipts",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "events": len(events),
                "contracts": result["admitted_contracts"],
                "rejection_counts": result["rejection_counts"],
            }
        )
    )


if __name__ == "__main__":
    main()
