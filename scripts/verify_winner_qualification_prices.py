"""Independent Decimal price/fee audit of NBA implication observations."""

import json
from decimal import Decimal
from pathlib import Path

from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_winner_qualification import SOURCE, catalog
from scripts.verify_kalshi_trade_inputs import price, taker_fee

OUT = Path("reports/kalshi/winner_qualification_v1")


def main():
    markets, _ = catalog()
    relations = {r["id"]: r for r in json.loads((OUT / "relations.json").read_text())}
    rows = json.loads((OUT / "quote_checks.json").read_text())
    raw = {}
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                bid = price(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = price(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = Decimal(str(bar.get("volume_fp", bar.get("volume")) or 0))
            except (TypeError, ValueError, KeyError):
                continue
            ts = bar["end_period_ts"]
            if (
                0 < bid <= ask < 1
                and ask - bid <= Decimal(".05")
                and volume > 0
                and timestamp(m["open_time"])
                <= ts
                < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
            ):
                raw[(ticker, ts)] = bid, ask
    for row in rows:
        relation = relations[row["relation"]]
        entry = row["entry"]
        if not relation["opened"] <= entry < relation["closed"]:
            raise ValueError("Outside shared lifetime")
        q = raw[(relation["qualifier"], entry)][1]
        w = 1 - raw[(relation["winner"], entry)][0]
        cost = q + w + (taker_fee(q, 100) + taker_fee(w, 100)) / 100
        if (
            abs(float(cost) - row["normal_unit_cost"]) > 1e-8
            or abs(float(cost + Decimal(".02")) - row["buffered_cost"]) > 1e-8
        ):
            raise ValueError("Observed price/fee mismatch")
        if row["normal_minimum_payout"] != 1 or row["exception_minimum_payout"] != 0:
            raise ValueError("Conditional risk mislabeled")
    result = {
        "status": "passed",
        "candidate_observations": len(rows),
        "method": "Raw common-hour asks, Decimal per-order rounded generic fees, shared lifetimes and explicit normal/exception payout labels",
        "scope": "Price/cost consistency, not atomic execution, historical rule authenticity or a zero-probability exception claim",
    }
    (OUT / "price_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
