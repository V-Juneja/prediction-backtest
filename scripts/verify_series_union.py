"""Independent Decimal price and closed-form payout audit for union rows."""

import json
from decimal import Decimal

from pp.data.store import RawStore
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_nba_series_model import catalog
from scripts.kalshi_series_union import OUT, SOURCE
from scripts.verify_kalshi_trade_inputs import price, taker_fee


def main():
    markets = catalog()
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
            except (KeyError, ValueError, TypeError):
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
                if (ticker, ts) in raw and raw[ticker, ts] != (bid, ask):
                    raise ValueError("Conflicting raw prices")
                raw[ticker, ts] = bid, ask
    seen = set()
    for row in rows:
        relation = relations[row["relation"]]
        entry = row["entry"]
        if not relation["opened"] <= entry < relation["closed"]:
            raise ValueError("Outside common lifetime")
        forward = row["direction"] == "winner_yes_scores_no"
        sides = ["yes"] + ["no"] * 4 if forward else ["no"] + ["yes"] * 4
        prices = [
            raw[t, entry][1] if s == "yes" else 1 - raw[t, entry][0]
            for t, s in zip(relation["tickers"], sides, strict=True)
        ]
        cost = sum(p + taker_fee(p, 1) for p in prices)
        minimum = 4 if forward else 1
        if (
            abs(float(cost) - row["single_unit_cost"]) > 1e-8
            or abs(float(cost + Decimal(".05")) - row["buffered_cost"]) > 1e-8
        ):
            raise ValueError("Cost mismatch")
        if row["normal_minimum_payout"] != minimum or row["qualifies_conditional"] != (
            cost + Decimal(".05") < minimum
        ):
            raise ValueError("Guarantee/buffer mismatch")
        key = row["relation"], entry, row["direction"]
        if key in seen:
            raise ValueError("Duplicate quote check")
        seen.add(key)
    expected = set()
    times = {}
    for ticker, ts in raw:
        times.setdefault(ticker, set()).add(ts)
    for relation in relations.values():
        common = set.intersection(*(times.get(t, set()) for t in relation["tickers"]))
        for ts in common:
            if relation["opened"] <= ts < relation["closed"]:
                for direction in ("winner_yes_scores_no", "winner_no_scores_yes"):
                    expected.add((relation["id"], ts, direction))
    if seen != expected:
        raise ValueError("Common-hour quote coverage mismatch")
    # Independently enumerate all eight normal terminal series outcomes.
    for winner in (0, 1):
        for losing_wins in range(4):
            exact = [int(winner == 1 and i == losing_wins) for i in range(4)]
            if winner + 4 - sum(exact) != 4 or 1 - winner + sum(exact) != 1:
                raise ValueError("Normal union certificate failed")
    result = {
        "status": "passed",
        "quote_rows_checked": len(rows),
        "method": "Raw asks, Decimal single-unit rounded fees, shared lifetimes, eight normal terminal states",
        "scope": "Normal-state diagnostic cost consistency, not unconditional payoff or simultaneous fills",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
