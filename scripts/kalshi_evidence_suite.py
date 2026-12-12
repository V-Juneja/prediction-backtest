"""Versioned exploratory tests of original ideas on existing archived data.

No claim of 100 completed backtests. One global chronological split; later period
is reused exploratory data, not the project's locked holdout. Quotes are candles.
"""

import json
import sys
from collections import defaultdict
from datetime import datetime
from itertools import chain, combinations
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from kalshi_weather_consistency import bounds, complete

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate

OUT = Path("reports/kalshi/evidence_suite_v1")


def timestamp(value):
    try:
        return int(datetime.fromisoformat(value).timestamp())
    except (ValueError, TypeError):
        return None


def load(sources=("kalshi",)):
    markets = {}
    bars = defaultdict(dict)
    hashes = set()
    invalid = defaultdict(int)
    for payload, meta in chain.from_iterable(RawStore().iter_records(source) for source in sources):
        hashes.add(meta["sha256"])
        d = json.loads(payload)
        if meta["url"].endswith("/historical/markets"):
            for m in d.get("markets", []):
                markets[m["ticker"]] = m
        elif "/candlesticks" in meta["url"]:
            for b in d.get("candlesticks", []):
                bars[d["ticker"]][b["end_period_ts"]] = b
    usable = {}
    quotes = {}
    for t, m in markets.items():
        end = timestamp(m.get("settlement_ts"))
        closed = timestamp(m.get("close_time"))
        opened = timestamp(m.get("open_time"))
        if end is None or opened is None or m.get("result") not in ("yes", "no"):
            invalid["missing_metadata"] += 1
            continue
        q = {}
        for ts, b in sorted(bars[t].items()):
            try:
                bid = float(b["yes_bid"]["close"])
                ask = float(b["yes_ask"]["close"])
                if not 0 < bid <= ask < 1:
                    invalid["invalid_or_boundary_quote"] += 1
                    continue
                if not opened <= ts < min(end, closed if closed is not None else end):
                    invalid["outside_lifetime"] += 1
                    continue
                if ask - bid > 0.05 or float(b.get("volume") or 0) <= 0:
                    invalid["wide_or_no_volume"] += 1
                    continue
                q[ts] = (bid, ask, float(b.get("volume") or 0))
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
        if q:
            usable[t] = m
            quotes[t] = q
    return usable, quotes, dict(invalid), sorted(hashes)


def order(m, t, ts, side, price, strategy):
    return Order(
        strategy,
        m.get("event_ticker") or t,
        ts,
        timestamp(m["settlement_ts"]),
        (Leg(t, side, price, float(m["result"] == side)),),
    )


def individual(markets, quotes):
    orders = defaultdict(list)
    for series in sorted({t.split("-")[0] for t in markets}):
        for label in ("calibration", "cell_calibration", "shrinkage"):
            orders[label + ":" + series] = []
    calibration = []
    for t, m in sorted(markets.items()):
        first = min(quotes[t])
        seen = set()
        series = t.split("-")[0]
        for ts, (bid, ask, volume) in sorted(quotes[t].items()):
            for side, price in [("yes", ask), ("no", 1 - bid)]:
                # Same rule tested by category without using category outcomes to choose entries.
                for label, lo, hi in [
                    ("longshot", 0.01, 0.10),
                    ("favorite", 0.90, 0.95),
                    ("favorite95", 0.95, 0.98),
                    ("favorite98", 0.98, 0.991),
                ]:
                    key = f"{label}_{side}:{series}"
                    if key not in seen and lo <= price < hi:
                        orders[key].append(order(m, t, ts, side, price, key))
                        seen.add(key)
            # Fixed decision anchored on first observed usable quote (not eventual close).
            if ts >= first + 86400 and "calibration" not in seen:
                calibration.append(
                    {
                        "ticker": t,
                        "event": m.get("event_ticker") or t,
                        "series": series,
                        "ts": ts,
                        "end": timestamp(m["settlement_ts"]),
                        "bid": bid,
                        "ask": ask,
                        "p": (bid + ask) / 2,
                        "y": float(m["result"] == "yes"),
                    }
                )
                seen.add("calibration")
    # Only labels resolved strictly before decision enter estimated bias.
    for r in sorted(calibration, key=lambda x: (x["ts"], x["ticker"])):
        hist = [h for h in calibration if h["series"] == r["series"] and h["end"] < r["ts"]]
        # Collapse dependent threshold contracts per event to avoid pseudo sample size.
        groups = defaultdict(list)
        for h in hist:
            groups[h["event"]].append(h["y"] - h["p"])
        if len(groups) < 20:
            continue
        bias = float(np.mean([np.mean(v) for v in groups.values()]))
        cell = [h for h in hist if int(h["p"] * 5) == int(r["p"] * 5)]
        cg = defaultdict(list)
        for h in cell:
            cg[h["event"]].append(h["y"] - h["p"])
        cell_bias = (sum(np.mean(v) for v in cg.values()) / (len(cg) + 20)) if len(cg) >= 10 else 0
        for label, p in [
            ("calibration", np.clip(r["p"] + bias, 0, 1)),
            ("cell_calibration", np.clip(r["p"] + cell_bias, 0, 1)),
            ("shrinkage", 0.9 * r["p"] + 0.05),
        ]:
            side = "yes" if p - r["ask"] >= (1 - p) - (1 - r["bid"]) else "no"
            price = r["ask"] if side == "yes" else 1 - r["bid"]
            winp = p if side == "yes" else 1 - p
            if winp - price - fee(price) >= 0.05:
                key = f"{label}:{r['series']}"
                orders[key].append(
                    order(markets[r["ticker"]], r["ticker"], r["ts"], side, price, key)
                )
    return orders


def spread_reversion(markets, quotes):
    """Original #24 proxy: wide relative spread, flat mid, delayed next-bar entry.

    Cannot establish absence of news. Buy chosen side at next close and exit one
    hour later at bid. One trade per contract, no overlapping repeated signals.
    """
    orders = defaultdict(list)
    checks = 0
    for t, m in sorted(markets.items()):
        rows = sorted(quotes[t].items())
        for i in range(12, len(rows) - 2):
            ts, q = rows[i]
            hist = rows[i - 12 : i]
            if any(hist[k + 1][0] - hist[k][0] != 3600 for k in range(11)):
                continue
            if ts - hist[-1][0] != 3600:
                continue
            width = q[1] - q[0]
            normal = float(np.median([v[1][1] - v[1][0] for v in hist]))
            checks += 1
            if (
                width < max(0.02, 2 * normal)
                or abs((q[0] + q[1] - hist[-1][1][0] - hist[-1][1][1]) / 2) > 0.005
            ):
                continue
            ent, eq = rows[i + 1]
            exit, xq = rows[i + 2]
            if ent - ts != 3600 or exit - ent != 3600:
                continue
            # Lower-priced side fixed by current information, not the next move.
            side = "yes" if (q[0] + q[1]) / 2 < 0.5 else "no"
            price = eq[1] if side == "yes" else 1 - eq[0]
            payout = xq[0] if side == "yes" else 1 - xq[1]
            key = "spread_reversion:" + t.split("-")[0]
            orders[key].append(
                Order(
                    key, m.get("event_ticker") or t, ent, exit, (Leg(t, side, price, payout),), True
                )
            )
            break
    return orders, checks


def structural(markets, quotes):
    orders = defaultdict(list)
    checks = defaultdict(int)
    groups = defaultdict(list)
    for t, m in markets.items():
        groups[m.get("event_ticker") or t].append(t)
    for t, qs in quotes.items():
        for ts, (bid, ask, _) in qs.items():
            checks["yes_no_complement"] += 1
            if ask + 1 - bid + fee(ask) + fee(1 - bid) < 1:
                raise AssertionError("Complement underpricing contradicts valid bid <= ask")
    for event, ts_list in sorted(groups.items()):
        if len(ts_list) > 50:
            continue
        # Complete temperature partition, verified by rule text not observed winners.
        if all(t.startswith("KXHIGHNY-") for t in ts_list) and complete(
            [bounds(markets[t].get("rules_primary", "")) for t in ts_list]
        ):
            common = sorted(set.intersection(*(set(quotes[t]) for t in ts_list)))
            from scipy.optimize import linprog

            n = len(ts_list)
            payoff = np.concatenate([np.eye(n), 1 - np.eye(n)], axis=1)
            for ts in common:
                # A general nonnegative portfolio over all YES/NO legs.
                prices = [quotes[t][ts][1] for t in ts_list] + [
                    1 - quotes[t][ts][0] for t in ts_list
                ]
                costs = np.array([p + fee(p) + 0.01 for p in prices])
                constraints = np.column_stack([costs[None, :] - payoff, np.ones(n)])
                solution = linprog(
                    np.r_[np.zeros(2 * n), -1.0],
                    A_ub=constraints,
                    b_ub=np.zeros(n),
                    bounds=[(0, 1)] * (2 * n) + [(None, None)],
                    method="highs",
                )
                checks["constraint_solver"] += 1
                if not solution.success:
                    raise RuntimeError("Constraint solver failed")
                if solution.x[-1] > 1e-8:
                    checks["constraint_solver_positive"] += 1
                for a, b in combinations(ts_list, 2):
                    checks["exclusive_pair"] += 1
                    legs = (
                        Leg(a, "no", 1 - quotes[a][ts][0], float(markets[a]["result"] == "no")),
                        Leg(b, "no", 1 - quotes[b][ts][0], float(markets[b]["result"] == "no")),
                    )
                    if sum(l.price + fee(l.price) + 0.01 for l in legs) < 1:
                        key = "exclusive_pair:KXHIGHNY"
                        orders[key].append(
                            Order(
                                key,
                                event,
                                ts,
                                max(timestamp(markets[t]["settlement_ts"]) for t in (a, b)),
                                legs,
                            )
                        )
            for kind in ("complete_yes", "complete_no"):
                for ts in common:
                    checks[kind] += 1
                    side = "yes" if kind == "complete_yes" else "no"
                    legs = tuple(
                        Leg(
                            t,
                            side,
                            quotes[t][ts][1] if side == "yes" else 1 - quotes[t][ts][0],
                            float(markets[t]["result"] == side),
                        )
                        for t in ts_list
                    )
                    cost = sum(l.price + fee(l.price) + 0.01 for l in legs)
                    guaranteed = 1 if side == "yes" else len(legs) - 1
                    if cost < guaranteed:
                        key = kind + ":KXHIGHNY"
                        orders[key].append(
                            Order(
                                key,
                                event,
                                ts,
                                max(timestamp(markets[t]["settlement_ts"]) for t in ts_list),
                                legs,
                            )
                        )
                        break
        # CPI nested thresholds: rule thresholds define implication.
        import re

        thresholds = []
        for t in ts_list:
            match = re.search(
                r"increases by more than\s+(-?\d+(?:\.\d+)?)%",
                markets[t].get("rules_primary", ""),
                re.IGNORECASE,
            )
            if match:
                thresholds.append((float(match.group(1)), t))
        for (low, lt), (high, ht) in combinations(sorted(thresholds), 2):
            if low >= high:
                continue
            for ts in sorted(set(quotes[lt]) & set(quotes[ht])):
                checks["nested_cpi"] += 1
                legs = (
                    Leg(lt, "yes", quotes[lt][ts][1], float(markets[lt]["result"] == "yes")),
                    Leg(ht, "no", 1 - quotes[ht][ts][0], float(markets[ht]["result"] == "no")),
                )
                if sum(l.price + fee(l.price) + 0.01 for l in legs) < 1:
                    key = "nested_cpi:KXCPI"
                    orders[key].append(
                        Order(
                            key,
                            event,
                            ts,
                            max(timestamp(markets[t]["settlement_ts"]) for t in (lt, ht)),
                            legs,
                        )
                    )
                    break
    return orders, checks


def bootstrap(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["event"]].append(r["net"] / r["cost"])
    values = np.array([np.mean(v) for v in groups.values()])
    if len(values) < 20:
        return None
    draws = np.random.default_rng(42).choice(values, (2000, len(values))).mean(axis=1)
    return np.quantile(draws, [0.025, 0.975]).tolist()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    markets, quotes, quality, hashes = load()
    orders = individual(markets, quotes)
    arb, checks = structural(markets, quotes)
    spread, spread_checks = spread_reversion(markets, quotes)
    checks["spread_reversion"] = spread_checks
    for key, values in spread.items():
        orders[key].extend(values)
    for key, values in arb.items():
        orders[key].extend(values)
    # Global time cutoff, NOT a separate 70% cutoff per candidate.
    event_times = defaultdict(list)
    for t, m in markets.items():
        event_times[m.get("event_ticker") or t].append(min(quotes[t]))
    ordered = sorted((min(v), k) for k, v in event_times.items())
    cutoff = ordered[int(0.7 * len(ordered))][0]
    # Group assignment determined once; events crossing cutoff remain development.
    later = {k for ts, k in ordered if ts >= cutoff}
    results = []
    alltrades = []
    for strategy, values in sorted(orders.items()):
        for split in ("development", "later_evaluation"):
            selected = [o for o in values if (o.event in later) == (split == "later_evaluation")]
            for stress in (0, 0.01, 0.02):
                stats, rows = simulate(selected, slippage=stress)
                stats.update(
                    strategy=strategy,
                    split=split,
                    slippage_per_leg=stress,
                    event_roi_ci_unadjusted=bootstrap(rows),
                )
                results.append(stats)
                if stress == 0:
                    alltrades.extend(dict(r, split=split) for r in rows)
    # Explicitly no profitability declaration: inference does not correct selection or shared days.
    manifest = {
        "version": 1,
        "contracts": len(markets),
        "events": len(event_times),
        "quality": quality,
        "input_sha256": hashes,
        "cutoff": cutoff,
        "structural_checks": dict(checks),
        "status": "exploratory; no audited historical fills; generic fee sensitivity; reused data",
        "benchmark": "no trade: zero PnL",
        "bankroll": 10000,
        "event_cash_cap": 100,
        "max_units": 100,
        "caveats": [
            "Archived metadata not point-in-time audited",
            "Hourly volume does not establish quote size",
            "Bootstrap by event is unadjusted and may miss dependence across days",
            "Price variants do not count as distinct original strategies",
            "No locked holdout accessed; later evaluation is exploratory reused data",
        ],
    }
    for name, value in [("manifest", manifest), ("results", results), ("trades", alltrades)]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2))
    print(
        json.dumps(
            {
                "contracts": len(markets),
                "events": len(event_times),
                "candidates": len(orders),
                "checks": dict(checks),
                "results": results[:3],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
