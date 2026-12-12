"""Original #13: disjoint exact-score union with explicit exception stress."""

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp
from scripts.kalshi_nba_series_model import catalog, parse

OUT = Path("reports/kalshi/series_union_v1")
SPEC = Path("experiments/specs/series_union_v1.json")
SOURCE = "kalshi_series_union_candles_v1"


def payouts(winner, scores):
    if len(scores) != 4 or any(not 0 <= p <= 1 for p in [winner, *scores]):
        raise ValueError("Five bounded payout fractions required")
    return winner + sum(1 - p for p in scores), 1 - winner + sum(scores)


def single_unit_cost(prices):
    return sum(p + fee(p, contracts=1) for p in prices)


def certificate():
    states = []
    for a in range(5):
        scores = [int(i == a) for i in range(4)]
        winner = int(a < 4)
        states.append({"winner": winner, "scores": scores, "payoffs": payouts(winner, scores)})
    return {
        "normal_states": states,
        "normal_minima": [min(s["payoffs"][i] for s in states) for i in range(2)],
        "exception_stress": [
            {
                "name": "truncated_official_winner_without_4x_score",
                "winner": 1,
                "scores": [0] * 4,
                "payoffs": payouts(1, [0] * 4),
            },
            {
                "name": "independent_fractional_cancellation_example",
                "winner": 0.5,
                "scores": [0.5] * 4,
                "payoffs": payouts(0.5, [0.5] * 4),
            },
        ],
        "strict_policy": "Abstain; normal minima are not global contractual guarantees",
    }


def prepare(markets):
    groups = defaultdict(lambda: {"winner": [], "scores": defaultdict(list)})
    for ticker, m in markets.items():
        c = parse(m)
        if c is None or c["kind"] not in ("winner", "score"):
            continue
        key = (c["season"], tuple(sorted(c["teams"])), c["team"])
        if c["kind"] == "winner":
            groups[key]["winner"].append(ticker)
        else:
            groups[key]["scores"][c["losing_wins"]].append(ticker)
    relations = []
    for (season, pair, team), g in sorted(groups.items()):
        if (
            len(g["winner"]) != 1
            or set(g["scores"]) != set(range(4))
            or any(len(v) != 1 for v in g["scores"].values())
        ):
            continue
        tickers = [g["winner"][0]] + [g["scores"][i][0] for i in range(4)]
        if any(
            markets[t].get("market_type") != "binary"
            or markets[t].get("notional_value_dollars") != "1.0000"
            for t in tickers
        ):
            continue
        opened = max(timestamp(markets[t]["open_time"]) for t in tickers)
        closed = min(
            timestamp(markets[t][k]) for t in tickers for k in ("close_time", "settlement_ts")
        )
        if opened >= closed:
            continue
        relations.append(
            {
                "id": f"{season}:{pair[0]}:{pair[1]}:{team}",
                "event": f"{season}:{pair[0]}:{pair[1]}",
                "team": team,
                "tickers": tickers,
                "opened": opened,
                "closed": closed,
            }
        )
    return relations


def quotes_from_raw(markets):
    quotes, hashes = defaultdict(dict), []
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = int(bar["end_period_ts"])
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.050000001
                    and volume > 0
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                ):
                    continue
                if ts in quotes[ticker] and quotes[ticker][ts] != (bid, ask):
                    raise RuntimeError("Conflicting cached quote")
                quotes[ticker][ts] = bid, ask
            except (ValueError, KeyError, TypeError):
                continue
    return quotes, hashes


def main():
    markets = catalog()
    relations = prepare(markets)
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["relations"] != len(relations):
        raise ValueError("Incomplete union collection")
    spec = json.loads(SPEC.read_text())
    quotes, hashes = quotes_from_raw(markets)
    checks, orders = [], defaultdict(list)
    for relation in relations:
        times = sorted(set.intersection(*(set(quotes[t]) for t in relation["tickers"])))
        entered = set()
        for ts in times:
            if not relation["opened"] <= ts < relation["closed"]:
                continue
            for name, direction in spec["directions"].items():
                prices = [
                    quotes[t][ts][1] if side == "yes" else 1 - quotes[t][ts][0]
                    for t, side in zip(relation["tickers"], direction["sides"], strict=True)
                ]
                cost = single_unit_cost(prices)
                buffered = cost + 0.05
                qualifies = buffered < direction["normal_minimum_payout"] - 1e-9
                checks.append(
                    {
                        "relation": relation["id"],
                        "entry": ts,
                        "direction": name,
                        "single_unit_cost": cost,
                        "buffered_cost": buffered,
                        "normal_minimum_payout": direction["normal_minimum_payout"],
                        "qualifies_conditional": qualifies,
                    }
                )
                if qualifies and name not in entered:
                    entered.add(name)
                    legs = tuple(
                        Leg(t, side, p, float(markets[t]["result"] == side))
                        for t, side, p in zip(
                            relation["tickers"], direction["sides"], prices, strict=True
                        )
                    )
                    orders[name].append(
                        Order(
                            "conditional_normal",
                            relation["event"],
                            ts,
                            max(
                                timestamp(markets[t]["settlement_ts"]) for t in relation["tickers"]
                            ),
                            legs,
                        )
                    )
    results, trades = [], []
    combined = [order for group in orders.values() for order in group]
    for slip in spec["slippage_per_entry_leg"]:
        stats, rows = simulate(combined, slippage=slip)
        results.append(
            dict(stats, model="conditional_normal", split="whole_shared_lifetime", slippage=slip)
        )
        if slip == 0:
            trades.extend(dict(r, split="whole_shared_lifetime") for r in rows)
    for slip in spec["slippage_per_entry_leg"]:
        stats, _ = simulate([], slippage=slip)
        results.append(
            dict(stats, model="strict_policy", split="whole_shared_lifetime", slippage=slip)
        )
    manifest = {
        "original_ids": [13],
        "scope": spec["scope"],
        "relations": len(relations),
        "quote_checks": len(checks),
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "input_sha256": sorted(
            set(
                hashes
                + [m["sha256"] for _, m in RawStore().iter_records("kalshi_nba_series_catalog_v1")]
            )
        ),
        "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "terms_sha256": [
            m["sha256"] for _, m in RawStore().iter_records("kalshi_nba_series_terms_v1")
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("relations", relations),
        ("certificate", certificate()),
        ("quote_checks", checks),
        ("results", results),
        ("trades", trades),
        ("manifest", manifest),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n")
    print(
        json.dumps(
            {"relations": len(relations), "quote_checks": len(checks), "trades": len(trades)}
        )
    )


if __name__ == "__main__":
    main()
