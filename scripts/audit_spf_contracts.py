"""Recheck advance GDP contracts at the new fixed pre-release decisions."""

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from scripts.audit_gdp_contracts import audit
from scripts.extract_spf_dispersion import GDP, OUT, ROOT
from scripts.kalshi_gdpnow_replay import catalog


def main():
    path = ROOT / "inputs.json"
    inputs = json.loads(path.read_text())
    labels = {r["target"]: r for r in inputs["rows"]}
    definitions = json.loads(Path("reports/kalshi/gdpnow_v1/event_definitions.json").read_text())
    markets, hashes = catalog()
    rows = audit(markets, definitions, json.loads(GDP.read_text())["releases"])
    events, excluded = [], []
    for row in rows:
        if not row["admitted"]:
            excluded.append({"event": row["event"], "reasons": row["exclusions"]})
            continue
        label = labels.get(row["target"])
        if label is None:
            excluded.append(
                {
                    "event": row["event"],
                    "reasons": {"missing_cross_checked_survey_label": len(row["admitted"])},
                }
            )
            continue
        contracts = []
        for c in row["admitted"]:
            market = markets[c["ticker"]]
            if (
                market.get("market_type") != "binary"
                or market.get("notional_value_dollars") != "1.0000"
                or market.get("strike_type") not in (None, "greater")
            ):
                raise ValueError("Unsupported GDP binary/strike type")
            if market.get("floor_strike") is not None and Decimal(
                str(market["floor_strike"])
            ) != Decimal(c["threshold"]):
                raise ValueError("GDP numeric threshold conflict")
            contracts.append({**c, "event": row["event"], "target": row["target"]})
        release = datetime.fromisoformat(label["release_date"]).replace(
            hour=8, minute=30, tzinfo=ZoneInfo("America/New_York")
        )
        events.append(
            {
                "event": row["event"],
                "target": row["target"],
                "decision": label["decision"],
                "release_date": label["release_date"],
                "release_ts": int(release.timestamp()),
                "contracts": contracts,
            }
        )
    events.sort(key=lambda r: r["target"])
    result = {
        "events": events,
        "admitted_contracts": sum(len(e["contracts"]) for e in events),
        "exclusions": excluded,
        "catalog_sha256": hashes,
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "scope": "Explicit advance-estimate GDP subset, first-release labels and exact binary thresholds; original rule/calendar receipts unverified",
    }
    (OUT / "input_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"events": len(events), "contracts": result["admitted_contracts"]}))


if __name__ == "__main__":
    main()
