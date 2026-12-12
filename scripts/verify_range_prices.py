"""Independent Decimal cost and raw-price audit of candidate bundle snapshots."""

import json
from decimal import Decimal

from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_range_replication import OUT, SOURCE, SPEC, quote_parameters
from scripts.verify_kalshi_trade_inputs import price, taker_fee


def main():
    spec = json.loads(SPEC.read_text())
    markets = json.loads((OUT / "selected_markets.json").read_text())
    relations = {r["id"]: r for r in json.loads((OUT / "relations.json").read_text())}
    checks = json.loads((OUT / "quote_checks.json").read_text())
    raw = {}
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
        if meta["params"] != quote_parameters(m, spec):
            continue
        for bar in json.loads(payload)["candlesticks"]:
            try:
                bid = price(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = price(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = Decimal(str(bar.get("volume_fp", bar.get("volume")) or 0))
            except (ValueError, TypeError, KeyError):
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
    for row in checks:
        relation = relations[row["relation"]]
        if row["minimum_payout"] != relation["certificates"][row["direction"]]["minimum_payout"]:
            raise ValueError("Payout certificate mismatch")
        for n in (1, 10, 50, 100):
            cost = Decimal(0)
            for leg in row["legs"]:
                bid, ask = raw[(leg["ticker"], row["entry"])]
                acquisition = ask if leg["side"] == "yes" else 1 - bid
                if price(leg["price"]) != acquisition:
                    raise ValueError("Observed ask mismatch")
                cost += acquisition + taker_fee(acquisition, n) / n
            if abs(float(cost) - row["fee_rounding_cost_per_unit"][str(n)]) > 1e-8:
                raise ValueError("Rounded per-order fee mismatch")
            if n == 100:
                if abs(float(cost) - row["modeled_unit_cost"]) > 1e-8:
                    raise ValueError("Modeled cost mismatch")
                if (
                    abs(float(cost + Decimal(".01") * len(row["legs"])) - row["buffered_cost"])
                    > 1e-8
                ):
                    raise ValueError("Execution buffer mismatch")
    result = {
        "status": "passed",
        "candidate_observations": len(checks),
        "method": "Exact raw minute close asks and Decimal per-order ceiling fees at 1/10/50/100 units; certified minimum payout cross-reference",
        "scope": "Observed prices and generic costs only; no atomic fills or executable size proof",
    }
    (OUT / "price_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
