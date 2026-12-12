"""Admit explicit Central Park daily amounts without reconstructing bad rules."""

import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp

SOURCE = "kalshi_rain_amount_catalog_v1"
OUT = Path("reports/kalshi/rain_amount_v1")


def parse(m):
    rule = " ".join(m.get("rules_primary", "").split())
    match = re.fullmatch(
        r"If the number of inches of precipitation recorded at Central Park, New York on ([A-Za-z]+ \d{1,2}, \d{4}) is strictly greater than (\d+(?:\.\d+)?|\.\d+)(?: according to the NWS Daily Climate Report)?, then the market resolves to Yes\.",
        rule,
    )
    if not match:
        raise ValueError("missing_threshold_or_unsupported_station_rule")
    target = datetime.strptime(match[1], "%B %d, %Y").date()
    if datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d").date() != target:
        raise ValueError("named_date_ticker_disagreement")
    try:
        amount, threshold = Decimal(str(m["expiration_value"])), Decimal(match[2])
    except InvalidOperation as exc:
        raise ValueError("nonnumeric_amount") from exc
    if not amount.is_finite() or not 0 <= amount <= 100 or threshold < 0 or threshold > 100:
        raise ValueError("invalid_amount_or_threshold")
    if m.get("result") not in ("yes", "no") or (amount > threshold) != (m["result"] == "yes"):
        raise ValueError("amount_binary_rule_conflict")
    if m.get("market_type") != "binary" or m.get("notional_value_dollars") != "1.0000":
        raise ValueError("nonbinary_or_notional")
    decision = int(
        datetime.combine(target, datetime.min.time(), tzinfo=ZoneInfo("America/New_York"))
        .replace(hour=6)
        .timestamp()
    )
    runtime = int(
        (
            datetime.combine(target, datetime.min.time(), tzinfo=UTC) - timedelta(hours=12)
        ).timestamp()
    )
    return {
        "ticker": m["ticker"],
        "event": m["event_ticker"],
        "target": target.isoformat(),
        "threshold": str(threshold),
        "amount": str(amount),
        "decision": decision,
        "runtime": runtime,
        "resolved": timestamp(m["settlement_ts"]),
    }


def prepare():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        for m in json.loads(payload)["markets"]:
            markets[m["ticker"]] = m
    valid, rejected = [], []
    for ticker, m in sorted(markets.items()):
        try:
            valid.append(parse(m))
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            rejected.append({"ticker": ticker, "reason": str(exc)})
    groups = defaultdict(list)
    for row in valid:
        groups[row["target"]].append(row)
    days = []
    for target, rows in sorted(groups.items()):
        if len({r["amount"] for r in rows}) != 1:
            rejected.extend(
                {"ticker": r["ticker"], "reason": "inconsistent_same_date_amount"} for r in rows
            )
            continue
        days.append(
            {
                "target": target,
                "amount": rows[0]["amount"],
                "runtime": rows[0]["runtime"],
                "decision": rows[0]["decision"],
                "resolved": max(r["resolved"] for r in rows),
                "contracts": [
                    {"ticker": r["ticker"], "event": r["event"], "threshold": r["threshold"]}
                    for r in rows
                    if Decimal(r["threshold"]) > 0
                ],
            }
        )
    targets = [d for d in days if d["contracts"]]
    if not targets:
        raise ValueError("No explicit nonzero rain amount targets")
    last = max(d["target"] for d in targets)
    days = [d for d in days if d["target"] <= last]
    return markets, days, rejected, hashes


def main():
    markets, days, rejected, hashes = prepare()
    result = {
        "catalog_contracts": len(markets),
        "daily_training_labels": len(days),
        "amount_target_days": sum(bool(d["contracts"]) for d in days),
        "amount_contracts": sum(len(d["contracts"]) for d in days),
        "days": days,
        "rejections": rejected,
        "rejection_counts": dict(Counter(r["reason"] for r in rejected)),
        "input_sha256": sorted(set(hashes)),
        "scope": "Numeric contract settlement labels, not complete independent daily climate observations; listing/complete-case selection and retrospective rules remain limitations",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                k: result[k]
                for k in (
                    "catalog_contracts",
                    "daily_training_labels",
                    "amount_target_days",
                    "amount_contracts",
                    "rejection_counts",
                )
            }
        )
    )


if __name__ == "__main__":
    main()
