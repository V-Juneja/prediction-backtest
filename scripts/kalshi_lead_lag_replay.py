"""Original #97 proxy: linked-contract lead/lag, with a full-hour entry delay.

Leader/follower are selected from trailing volume only. Online regression targets
price changes after the entry delay; every training target ends before signal.
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, load, timestamp

OUT = Path("reports/kalshi/lead_lag_replay_v1")
H = 3600


def regression(leader, follower, ts):
    pairs = []
    for s in sorted(set(leader) & set(follower)):
        if not ts - 48 * H <= s <= ts - 2 * H:
            continue
        if s - H not in leader or s + H not in follower or s + 2 * H not in follower:
            continue
        mid = lambda q: (q[0] + q[1]) / 2
        pairs.append(
            (mid(leader[s]) - mid(leader[s - H]), mid(follower[s + 2 * H]) - mid(follower[s + H]))
        )
    if len(pairs) < 12:
        return None
    x, y = np.array(pairs).T
    xc = x - x.mean()
    yc = y - y.mean()
    slope = float(np.clip(np.dot(xc, yc) / (np.dot(xc, xc) + 1e-4), -3, 3))
    return float(y.mean() - slope * x.mean()), slope, len(pairs)


def main():
    markets, quotes, _quality, hashes = load()
    groups = defaultdict(list)
    for t, m in markets.items():
        groups[m.get("event_ticker") or t].append(t)
    orders = defaultdict(list)
    signals = []
    unpriced = []
    checks = defaultdict(int)
    event_times = {e: min(min(quotes[t]) for t in tickers) for e, tickers in groups.items()}
    events = sorted(groups, key=lambda e: (event_times[e], e))
    later = set(events[int(0.7 * len(events)) :])
    for event, tickers in sorted(groups.items()):
        if len(tickers) < 2:
            continue
        times = sorted(set.union(*(set(quotes[t]) for t in tickers)))
        for ts in times:
            ranking = []
            for t in tickers:
                past = [q[2] for s, q in quotes[t].items() if ts - 12 * H <= s < ts]
                if len(past) >= 6 and ts in quotes[t] and ts - H in quotes[t]:
                    ranking.append((sum(past), t))
            if len(ranking) < 2:
                continue
            ranking.sort(reverse=True)
            leader = ranking[0][1]
            follower = ranking[1][1]
            fit = regression(quotes[leader], quotes[follower], ts)
            if fit is None:
                continue
            checks["fitted_pair_hours"] += 1
            alpha, beta, n = fit
            delta = sum(quotes[leader][ts][:2]) / 2 - sum(quotes[leader][ts - H][:2]) / 2
            if abs(delta) < 0.02:
                continue
            entry = ts + H
            exit = ts + 2 * H
            if entry not in quotes[follower]:
                continue
            if exit >= min(
                timestamp(markets[follower]["close_time"]),
                timestamp(markets[follower]["settlement_ts"]),
            ):
                continue
            ebid, eask, _ = quotes[follower][entry]
            forecast = float(np.clip((ebid + eask) / 2 + alpha + beta * delta, 0, 1))
            choices = [
                (forecast - eask - fee(eask) - fee(forecast), "yes", eask),
                (
                    (1 - forecast) - (1 - ebid) - fee(1 - ebid) - fee(1 - forecast),
                    "no",
                    1 - ebid,
                ),
            ]
            edge, side, price = max(choices)
            if edge < 0.01:
                continue
            name = "lead_lag:" + follower.split("-")[0]
            # Freeze entry before looking for an exit quote. Missing exit data is
            # reported, never used to try a different later entry in this event.
            if exit not in quotes[follower]:
                unpriced.append(
                    {
                        "strategy": name,
                        "event": event,
                        "signal_ts": ts,
                        "entry": entry,
                        "exit": exit,
                        "follower": follower,
                        "side": side,
                        "price": price,
                    }
                )
                break
            xbid, xask, _ = quotes[follower][exit]
            payout = xbid if side == "yes" else 1 - xask
            orders[name].append(
                Order(name, event, entry, exit, (Leg(follower, side, price, payout),), True)
            )
            signals.append(
                {
                    "strategy": name,
                    "event": event,
                    "signal_ts": ts,
                    "entry": entry,
                    "exit": exit,
                    "leader": leader,
                    "follower": follower,
                    "training_pairs": n,
                    "alpha": alpha,
                    "beta": beta,
                    "leader_delta": delta,
                    "expected_edge": edge,
                }
            )
            break
    results = []
    trades = []
    for name in sorted(orders):
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[name] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in (0, 0.01, 0.02):
                stats, rows = simulate(selected, slippage=slip)
                stats.update(
                    strategy=name,
                    split=split,
                    slippage_per_leg=slip,
                    event_roi_ci_unadjusted=bootstrap(rows),
                )
                results.append(stats)
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "scope": "Exploratory online price-lead/lag proxy with one-hour latency, not a proven cross-venue strategy",
        "contracts": len(markets),
        "events": len(groups),
        "checks": dict(checks),
        "signals": len(signals),
        "unpriced_entries": len(unpriced),
        "input_hashes": hashes,
        "caveats": [
            "Hourly snapshots do not establish executable fills or precise feed timing",
            "Event role selection and regression use only prior prices/volumes",
            "Few independent events; reused sample and unadjusted intervals",
            "Later sample can omit entire categories",
            "Signal is evaluated before a one-hour delay; entry price is observed after delay and exit price never selects the trade",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("signals", signals),
        ("unpriced_entries", unpriced),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                "checks": dict(checks),
                "signals": len(signals),
                "results": [r for r in results if r["slippage_per_leg"] == 0],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
