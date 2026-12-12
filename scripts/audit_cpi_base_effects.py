"""Explicit YoY rules checked against independently dated NSA index labels."""

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pp.data.store import RawStore
from scripts.collect_cpi_vintages import OUT
from scripts.extract_cpi_vintages import DATA, shift
from scripts.kalshi_evidence_suite import timestamp


def parse(m):
    rule = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If the Consumer Price Index \(CPI\) increases by more than (-?\d+(?:\.\d+)?)%{1,2} in the twelve months ending ([A-Za-z]+) (20\d{2}) \(as represented by the one-decimal place value reported by the Bureau of Labor Statistics\), then the market resolves to Yes\.",
        rule,
    )
    if not match:
        raise ValueError("unsupported_or_missing_primary_threshold")
    target = datetime.strptime(f"{match[2]} {match[3]}", "%B %Y").strftime("%Y-%m")
    if datetime.strptime(m["event_ticker"].split("-")[1], "%y%b").strftime("%Y-%m") != target:
        raise ValueError("primary_target_ticker_disagreement")
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
    ):
        raise ValueError("nonbinary_or_unresolved")
    threshold = Decimal(match[1])
    if threshold * 10 != (threshold * 10).to_integral_value():
        raise ValueError("unsupported_threshold_precision")
    try:
        label = Decimal(str(m.get("expiration_value")).removesuffix("%"))
        if not label.is_finite():
            label = None
    except InvalidOperation:
        label = None
    decision_month = shift(target, 1)
    decision = int(
        datetime.strptime(decision_month, "%Y-%m").replace(hour=12, tzinfo=UTC).timestamp()
    )
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "target": target,
        "threshold": str(threshold),
        "metadata_numeric_label": str(label) if label is not None else None,
        "duplicate_percent_typography": "%%" in rule,
        "decision": decision,
        "resolved": timestamp(m["settlement_ts"]),
    }


def catalog():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_cpi_yoy_catalog_v1"):
        hashes.append(meta["sha256"])
        for m in json.loads(payload)["markets"]:
            if m["ticker"].split("-")[0] in ("CPIYOY", "KXCPIYOY"):
                markets[m["ticker"]] = m
    return markets, hashes


def prepare(markets, data):
    releases = {r["target"]: r for r in data["first_releases"]}
    groups, rejected = defaultdict(list), []
    for ticker, m in sorted(markets.items()):
        try:
            c = parse(m)
            release = releases.get(c["target"])
            if release is None or release["yoy"] is None:
                raise ValueError("no_first_release_index_or_year_ago_base")
            if release["yoy"]["headline"] is None:
                raise ValueError("published_index_rounding_ambiguity")
            actual = Decimal(release["yoy"]["headline"])
            if (actual > Decimal(c["threshold"])) != (m["result"] == "yes"):
                raise ValueError("official_headline_binary_outcome_conflict")
            if (
                c["metadata_numeric_label"] is not None
                and Decimal(c["metadata_numeric_label"]) != actual
            ):
                raise ValueError("numeric_metadata_differs_from_first_headline")
            c["actual"] = str(actual)
            c["release_available"] = release["available"]
            groups[c["target"]].append(c)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    events = []
    for target, contracts in sorted(groups.items()):
        if len({c["event"] for c in contracts}) != 1:
            raise ValueError("Duplicate canonical target month")
        events.append(
            {
                "target": target,
                "event": contracts[0]["event"],
                "decision": contracts[0]["decision"],
                "contracts": contracts,
            }
        )
    return events, rejected


def main():
    markets, hashes = catalog()
    data = json.loads(DATA.read_text())
    events, rejected = prepare(markets, data)
    result = {
        "catalog_contracts": len(markets),
        "admitted_events": len(events),
        "admitted_contracts": sum(len(e["contracts"]) for e in events),
        "events": events,
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "scope": "Normal first-release index/headline rule agreement; unavailable-source fallback events are not reconstructed",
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
