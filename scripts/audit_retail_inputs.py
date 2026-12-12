"""Retail numerical agreement is separate from an authenticated underlying definition."""

import json
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal

from pp.data.store import RawStore
from scripts.collect_retail_releases import OUT
from scripts.extract_retail_releases import DATA

LEGACY_DEFINITION = "The Underlying for this Contract is the advance estimate of growth in retail and food services sales for <month> according to the U.S. Census Bureau, adjusted for seasonal variation and holiday and trading-day differences, but not for price changes, and rounded to a tenth of a percentage point."


def catalog():
    markets, hashes = {}, []
    for source in ("kalshi_unresolved_catalog_v1", "kalshi_economics_research_v1"):
        for payload, meta in RawStore().iter_records(source):
            selected = [
                m
                for m in json.loads(payload).get("markets", [])
                if m["ticker"].startswith(("KXUSRETAIL-", "RETAIL-"))
            ]
            if selected:
                hashes.append(meta["sha256"])
            for market in selected:
                ticker = market["ticker"]
                if ticker in markets and markets[ticker] != market:
                    raise ValueError("Conflicting retail catalog snapshots")
                markets[ticker] = market
    return markets, hashes


def parse(m):
    rule = " ".join(m.get("rules_primary", "").split())
    newer = re.fullmatch(
        r"If (?:the )?United States retail sales MoM for ([A-Za-z]+) (20\d{2}) is above (-?\d+(?:\.\d+)?)%, then the market resolves to Yes\.",
        rule,
    )
    legacy = re.fullmatch(
        r"If retail sales grow by more than (-?\d+(?:\.\d+)?)% in ([A-Za-z]+) (20\d{2}), then the market resolves to Yes\.",
        rule,
    )
    if newer:
        month, year, threshold = newer.groups()
    elif legacy:
        threshold, month, year = legacy.groups()
    else:
        raise ValueError("unsupported_primary_rule")
    value = Decimal(threshold)
    if not value.is_finite() or value * 10 != (value * 10).to_integral_value():
        raise ValueError("unsupported_threshold")
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("result") not in ("yes", "no")
        or m.get("strike_type") != "greater"
    ):
        raise ValueError("unsupported_binary_settlement")
    if Decimal(str(m["floor_strike"])) != value:
        raise ValueError("threshold_conflict")
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "target": datetime.strptime(month + " " + year, "%B %Y").strftime("%Y-%m"),
        "threshold": str(value),
        "definition_certified": " ".join(m.get("rules_secondary", "").split()) == LEGACY_DEFINITION,
    }


def main():
    markets, hashes = catalog()
    releases = {r["target"]: r for r in json.loads(DATA.read_text())["first_releases"]}
    diagnostics, admitted, rejected = [], [], []
    for ticker, market in sorted(markets.items()):
        try:
            row = parse(market)
            release = releases.get(row["target"])
            if not release or not release["change"] or release["change"]["headline"] is None:
                raise ValueError("missing_certified_first_release")
            actual = Decimal(release["change"]["headline"])
            numerical = actual == Decimal(str(market["expiration_value"]).removesuffix("%")) and (
                actual > Decimal(row["threshold"])
            ) == (market["result"] == "yes")
            row.update(
                numerical_agreement=numerical,
                actual=str(actual),
                release_date=release["release_date"],
                decision=release["decision"],
            )
            row["actual_close_date_agreement"] = (
                datetime.fromisoformat(market["close_time"]).date().isoformat()
                == release["release_date"]
            )
            diagnostics.append(row)
            if not row["definition_certified"]:
                raise ValueError(
                    "missing_explicit_Census_advance_headline_definition_and_series_source_conflict"
                )
            if not numerical:
                raise ValueError("first_release_settlement_conflict")
            if not row["actual_close_date_agreement"]:
                raise ValueError("source_actual_close_date_conflict")
            if row["decision"] is None:
                raise ValueError("holiday_decision")
            admitted.append(row)
        except (ValueError, KeyError, TypeError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    result = {
        "catalog_contracts": len(markets),
        "admitted": admitted,
        "diagnostics": diagnostics,
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "catalog_sha256": hashes,
        "scope": "Numerical agreement does not certify missing underlying definitions. Current series source conflict is unresolved; no inferred rule repair.",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "catalog_contracts": len(markets),
                "admitted_contracts": len(admitted),
                "numerical_matches": sum(r["numerical_agreement"] for r in diagnostics),
                "rejection_counts": result["rejection_counts"],
            }
        )
    )


if __name__ == "__main__":
    main()
