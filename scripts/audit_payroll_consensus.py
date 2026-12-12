"""Normal PAYROLLS outcomes only; preserve expiration-correction caveats."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from pp.data.store import RawStore
from scripts.extract_payroll_consensus import OUT, ROOT


def catalog():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_payroll_consensus_catalog_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            ticker = market["ticker"]
            if ticker in markets and markets[ticker] != market:
                raise ValueError("Conflicting payroll catalog snapshots")
            markets[ticker] = market
    return markets, hashes


def parse(m):
    if not m["ticker"].startswith("KXPAYROLLS-"):
        raise ValueError("outside_PAYROLLS_definition")
    rule = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If the increase in total non-farm payroll employment is above (-?[\d,]+) as reported by the Bureau of Labor Statistics Monthly Employment Situation Report for the month of ([A-Za-z]+) (20\d{2}), then the market resolves to Yes\.",
        rule,
    )
    if not match:
        raise ValueError("unsupported_explicit_payroll_change_rule")
    if (
        " ".join(m.get("rules_secondary", "").split())
        != "The market closes at 8:29 AM ET on the expected date of the data release."
    ):
        raise ValueError("unexpected_release_close_definition")
    threshold = Decimal(match[1].replace(",", ""))
    target = datetime.strptime(match[2] + " " + match[3], "%B %Y").strftime("%Y-%m")
    expected_event = "KXPAYROLLS-" + datetime.strptime(target, "%Y-%m").strftime("%y%b").upper()
    if m["event_ticker"] != expected_event or not m["ticker"].startswith(expected_event + "-"):
        raise ValueError("ticker_target_conflict")
    if (
        m.get("market_type") != "binary"
        or m.get("notional_value_dollars") != "1.0000"
        or m.get("strike_type") != "greater"
        or m.get("result") not in ("yes", "no")
        or Decimal(str(m["floor_strike"])) != threshold
    ):
        raise ValueError("binary_threshold_conflict")
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "target": target,
        "threshold_jobs": str(threshold),
    }


def main():
    inputs_path = ROOT / "inputs.json"
    current = {r["target"]: r for r in json.loads(inputs_path.read_text())["current"]}
    bridge = json.loads((ROOT / "terms_text.json").read_text())
    terms = [(p, m) for p, m in RawStore().iter_records("kalshi_payroll_consensus_terms_v1")]
    if len(terms) != 1 or terms[0][1]["sha256"] != bridge["pdf_sha256"]:
        raise ValueError("PAYROLLS terms bridge mismatch")
    text = " ".join(bridge["text"].split())
    for fragment in (
        "change in total nonfarm payroll employment reported by the Bureau of Labor Statistics",
        "Expiration time: The Expiration time of the Contract shall be 10:00 AM ET.",
        "Revisions to the Underlying made after Expiration will not be accounted",
    ):
        if fragment not in text:
            raise ValueError("Unexpected PAYROLLS settlement terms")
    markets, hashes = catalog()
    groups, excluded = defaultdict(list), []
    for ticker, market in sorted(markets.items()):
        try:
            row = parse(market)
            source = current.get(row["target"])
            if source is None:
                raise ValueError("outside_frozen_three_forecast_dates")
            actual = Decimal(source["first_print_jobs"])
            if Decimal(str(market["expiration_value"]).replace(",", "")) != actual or (
                actual > Decimal(row["threshold_jobs"])
            ) != (market["result"] == "yes"):
                raise ValueError("normal_first_report_settlement_conflict")
            close = datetime.fromisoformat(market["close_time"])
            released = datetime.fromisoformat(
                source["release_date"] + "T" + source["release_time_utc"]
            ).replace(tzinfo=UTC)
            if close.date().isoformat() != source["release_date"] or close >= released:
                raise ValueError("release_close_calendar_conflict")
            row.update(
                decision=source["decision"],
                release_date=source["release_date"],
                actual_jobs=str(actual),
                release_ts=int(released.timestamp()),
            )
            groups[row["target"]].append(row)
        except (ValueError, KeyError, TypeError) as exc:
            excluded.append({"ticker": ticker, "reason": str(exc)})
    events = [
        {k: contracts[0][k] for k in ("target", "event", "decision", "release_date", "release_ts")}
        | {"contracts": contracts}
        for _, contracts in sorted(groups.items())
    ]
    result = {
        "catalog_contracts": len(markets),
        "admitted_contracts": sum(len(e["contracts"]) for e in events),
        "events": events,
        "rejections": excluded,
        "rejection_counts": dict(Counter(r["reason"] for r in excluded)),
        "catalog_sha256": hashes,
        "input_sha256": hashlib.sha256(inputs_path.read_bytes()).hexdigest(),
        "terms_pdf_sha256": bridge["pdf_sha256"],
        "scope": "Observed normal first-report agreement only; PAYROLLS value at10AM ET can include earlier corrections, and current terms are not authenticated historical versions",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "admitted_events": len(events),
                "admitted_contracts": result["admitted_contracts"],
                "rejection_counts": result["rejection_counts"],
            }
        )
    )


if __name__ == "__main__":
    main()
