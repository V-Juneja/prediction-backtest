"""Original #42: published single-decimal CPI threshold probabilities.

Simple trailing-release Gaussian baselines, with and without the 0.05-point
rounding boundary. Uses only earlier settled official values; no nowcast claim.
"""

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, timestamp

OUT = Path("reports/kalshi/cpi_rounding_replay_v2")


def probability(threshold, mean, sigma, rounded=True):
    return float(norm.sf((threshold + (0.05 if rounded else 0) - mean) / sigma))


def main():
    markets = {}
    bars = defaultdict(dict)
    hashes = set()
    for payload, meta in RawStore().iter_records("kalshi"):
        d = json.loads(payload)
        hashes.add(meta["sha256"])
        if meta["url"].endswith("/historical/markets"):
            for m in d["markets"]:
                if m["ticker"].startswith(("KXCPI-", "CPI-")):
                    markets[m["ticker"]] = m
        elif "/candlesticks" in meta["url"] and d.get("ticker", "").startswith(("KXCPI-", "CPI-")):
            for b in d["candlesticks"]:
                bars[d["ticker"]][b["end_period_ts"]] = b
    groups = defaultdict(list)
    for t, m in markets.items():
        groups[m["event_ticker"]].append(t)
    events = []
    excluded = defaultdict(int)
    for event, tickers in sorted(groups.items()):
        try:
            values = {float(markets[t]["expiration_value"]) for t in tickers}
            if len(values) != 1:
                excluded["inconsistent_settlement_values"] += 1
                continue
            actual = values.pop()
            min(timestamp(markets[t]["open_time"]) for t in tickers)
            settled = max(timestamp(markets[t]["settlement_ts"]) for t in tickers)
            target = datetime.strptime(event.split("-")[1], "%y%b")
            year = target.year + int(target.month == 12)
            month = 1 if target.month == 12 else target.month + 1
            decision = int(datetime(year, month, 1, 12, tzinfo=UTC).timestamp())
            if decision >= settled:
                continue
            valid = []
            for t in tickers:
                m = markets[t]
                match = re.search(
                    r"(?:more than|above)\s+(-?\d+(?:\.\d+)?)%",
                    m.get("rules_primary", ""),
                    re.IGNORECASE,
                )
                if not match:
                    continue
                threshold = float(match.group(1))
                if m.get("result") not in ("yes", "no") or (actual > threshold) != (
                    m["result"] == "yes"
                ):
                    excluded["outcome_disagrees"] += 1
                    continue
                valid.append((t, threshold))
            events.append(
                {
                    "event": event,
                    "decision": decision,
                    "settled": settled,
                    "actual": actual,
                    "tickers": valid,
                }
            )
        except (ValueError, TypeError, KeyError):
            excluded["invalid_metadata"] += 1
    events.sort(key=lambda e: e["decision"])
    later = {e["event"] for e in events[int(0.7 * len(events)) :]}
    predictions = []
    orders = defaultdict(list)
    for e in events:
        past = sorted(
            [h for h in events if h["settled"] < e["decision"]], key=lambda h: h["settled"]
        )
        if len(past) < 12:
            continue
        # Fixed calendar decision, then first qualifying quote in the next seven days.
        entry_times = sorted(
            {
                ts
                for t, _ in e["tickers"]
                for ts in bars[t]
                if e["decision"] + 60 <= ts <= e["decision"] + 7 * 86400
            }
        )
        for lookback in (6, 12):
            history = np.array([h["actual"] for h in past[-lookback:]])
            mean = float(history.mean())
            sigma = max(0.1, float(history.std(ddof=1)))
            for rounded in (True, False):
                name = f"cpi_last{lookback}_" + ("rounded" if rounded else "unrounded_control")
                for entry in entry_times:
                    options = []
                    for t, threshold in e["tickers"]:
                        b = bars[t].get(entry)
                        m = markets[t]
                        if b is None or not entry < min(
                            timestamp(m["close_time"]), timestamp(m["settlement_ts"])
                        ):
                            continue
                        try:
                            bid = float(b["yes_bid"]["close"])
                            ask = float(b["yes_ask"]["close"])
                            if (
                                not 0 < bid <= ask < 1
                                or ask - bid > 0.05
                                or float(b.get("volume") or 0) <= 0
                            ):
                                continue
                        except (TypeError, ValueError, KeyError):
                            continue
                        p = probability(threshold, mean, sigma, rounded)
                        predictions.append(
                            {
                                "model": name,
                                "event": e["event"],
                                "ticker": t,
                                "entry": entry,
                                "p": p,
                                "bid": bid,
                                "ask": ask,
                                "train_releases": len(past),
                                "mean": mean,
                                "sigma": sigma,
                                "outcome": int(m["result"] == "yes"),
                            }
                        )
                        for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                            if winp - price - fee(price) >= 0.05:
                                options.append((winp - price - fee(price), t, side, price))
                    if options:
                        _, t, side, price = max(options)
                        orders[name].append(
                            Order(
                                name,
                                e["event"],
                                entry,
                                timestamp(markets[t]["settlement_ts"]),
                                (Leg(t, side, price, float(markets[t]["result"] == side)),),
                            )
                        )
                        break
    results = []
    trades = []
    for lookback in (6, 12):
        for suffix in ("rounded", "unrounded_control"):
            name = f"cpi_last{lookback}_{suffix}"
            for split in ("development", "later_evaluation"):
                chosen = [
                    o for o in orders[name] if (o.event in later) == (split == "later_evaluation")
                ]
                for slip in (0, 0.01, 0.02):
                    stats, rows = simulate(chosen, slippage=slip)
                    stats.update(
                        model=name,
                        split=split,
                        slippage=slip,
                        event_roi_ci_unadjusted=bootstrap(rows),
                    )
                    results.append(stats)
                    if slip == 0:
                        trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "scope": "Exploratory rounding sensitivity of a simple trailing-CPI baseline, not a component nowcast",
        "events": len(events),
        "later_events": len(later),
        "excluded": dict(excluded),
        "input_hashes": sorted(hashes),
        "caveats": [
            "Original open-plus-24h v1 generated zero predictions; v2 is an exploratory quote-coverage repair with a fixed calendar window",
            "Few monthly independent events",
            "Generic fees; hypothetical candle quotes",
            "Historical metadata availability unaudited",
            "Two trailing windows and rounding controls are variants, not four independent original ideas",
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                "events": len(events),
                "predictions": len(predictions),
                "results": [r for r in results if r["slippage"] == 0],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
