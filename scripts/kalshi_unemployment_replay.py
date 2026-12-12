"""Original #44: causal settled-label unemployment baselines, not macro nowcasts."""

import hashlib
import itertools
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_economic_catalog import SOURCE
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/unemployment_v1")
SPEC = Path("experiments/specs/unemployment_v1.json")
CANDLES = "kalshi_unemployment_candles_v1"


def catalog():
    markets = {}
    hashes = []
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            if market["ticker"].split("-")[0] in ("KXU3", "U3"):
                markets[market["ticker"]] = market
    return markets, hashes


def prepare(markets):
    groups = defaultdict(list)
    invalid = defaultdict(int)
    for ticker, m in markets.items():
        groups[m["event_ticker"]].append(ticker)
    events = []
    seen = set()
    for event, tickers in sorted(groups.items()):
        try:
            target = datetime.strptime(event.split("-")[1], "%y%b")
            values = {float(str(markets[t]["expiration_value"]).removesuffix("%")) for t in tickers}
            if len(values) != 1 or not np.isfinite(next(iter(values))):
                invalid["inconsistent_label"] += 1
                continue
            actual = values.pop()
            if not 0 <= actual <= 100:
                invalid["label_range"] += 1
                continue
            month = target.strftime("%Y-%m")
            if month in seen:
                raise ValueError("Duplicate canonical target month")
            settled = max(timestamp(markets[t]["settlement_ts"]) for t in tickers)
            decision = int(
                datetime(
                    target.year + int(target.month == 12),
                    1 if target.month == 12 else target.month + 1,
                    1,
                    12,
                    tzinfo=UTC,
                ).timestamp()
            )
            valid = []
            for ticker in tickers:
                m = markets[ticker]
                match = re.fullmatch(
                    r"If the (?:seasonally adjusted )?unemployment rate \(U-3\)(?: reported by the Bureau of Labor Statistics in the Employment Situation Report)? is above (\d+(?:\.\d+)?)% in ([A-Za-z]+) (\d{4}),? then the market resolves to Yes\.",
                    " ".join(m.get("rules_primary", "").split()),
                )
                if not match or datetime.strptime(f"{match[2]} {match[3]}", "%B %Y") != target:
                    invalid["unsupported_rule"] += 1
                    continue
                threshold = float(match[1])
                if m.get("result") not in ("yes", "no") or (actual > threshold) != (
                    m["result"] == "yes"
                ):
                    invalid["label_rule_conflict"] += 1
                    continue
                valid.append((ticker, threshold))
            if valid:
                seen.add(month)
                events.append(
                    {
                        "event": event,
                        "target": month,
                        "actual": actual,
                        "decision": decision,
                        "resolved": settled,
                        "tickers": valid,
                    }
                )
        except (ValueError, TypeError, KeyError, IndexError):
            invalid["metadata_error"] += 1
    return sorted(events, key=lambda e: e["target"]), dict(invalid)


def estimate(event, events, model, spec):
    history = sorted(
        (e for e in events if e["target"] < event["target"] and e["resolved"] < event["decision"]),
        key=lambda e: e["target"],
    )
    if len(history) < spec["lookback_months"]:
        return None
    recent = history[-spec["lookback_months"] :]

    def month_index(target):
        year, month = map(int, target.split("-"))
        return year * 12 + month

    months = [month_index(e["target"]) for e in recent] + [month_index(event["target"])]
    if any(b - a != 1 for a, b in itertools.pairwise(months)):
        return None
    values = np.array([e["actual"] for e in recent])
    if model == "last_value":
        mean, sigma = float(values[-1]), float(np.diff(values).std(ddof=1))
    elif model == "trailing_mean_control":
        mean, sigma = float(values.mean()), float(values.std(ddof=1))
    else:
        raise ValueError("Unknown model")
    return mean, max(spec["minimum_sigma_percentage_points"], sigma), len(history)


def quotes_from_raw(markets):
    quotes = defaultdict(dict)
    hashes = []
    invalid = defaultdict(int)
    for payload, meta in RawStore().iter_records(CANDLES):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        market = markets[ticker]
        opened, closed, settled = (
            timestamp(market[k]) for k in ("open_time", "close_time", "settlement_ts")
        )
        for bar in json.loads(payload)["candlesticks"]:
            try:
                ts = bar["end_period_ts"]
                bid = float(bar["yes_bid"].get("close_dollars", bar["yes_bid"].get("close")))
                ask = float(bar["yes_ask"].get("close_dollars", bar["yes_ask"].get("close")))
                volume = float(bar.get("volume_fp", bar.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and volume > 0
                    and opened <= ts < min(closed, settled)
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                quotes[ticker][ts] = bid, ask, volume
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)


def replay(events, markets, quotes, spec):
    orders = defaultdict(list)
    predictions = []
    diagnostics = defaultdict(int)
    for event in events:
        times = sorted(
            {
                ts
                for ticker, _ in event["tickers"]
                for ts in quotes.get(ticker, {})
                if event["decision"] + 3600 <= ts <= event["decision"] + 7 * 86400
            }
        )
        if not times:
            diagnostics["no_common_first_entry"] += 1
            continue
        entry = times[0]
        for model in spec["models"]:
            parameters = estimate(event, events, model, spec)
            if parameters is None:
                diagnostics[model + ":insufficient_history"] += 1
                continue
            mean, sigma, n = parameters
            options = []
            for ticker, threshold in event["tickers"]:
                if entry not in quotes.get(ticker, {}):
                    continue
                bid, ask, _ = quotes[ticker][entry]
                p = float(
                    norm.sf(
                        (threshold + spec["rounding_boundary_percentage_points"] - mean) / sigma
                    )
                )
                predictions.append(
                    {
                        "model": model,
                        "event": event["event"],
                        "ticker": ticker,
                        "decision": event["decision"],
                        "entry": entry,
                        "mean": mean,
                        "sigma": sigma,
                        "p": p,
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[ticker]["result"] == "yes"),
                        "training_months": n,
                    }
                )
                for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = winp - price - fee(price)
                    if edge >= spec["minimum_net_edge"]:
                        options.append((edge, ticker, side, price, winp))
            if options:
                _, ticker, side, price, winp = max(options, key=lambda o: (o[0], o[1], o[2]))
                orders[model].append(
                    Order(
                        model,
                        event["event"],
                        entry,
                        timestamp(markets[ticker]["settlement_ts"]),
                        (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                        forecast_win_probability=winp,
                    )
                )
    return orders, predictions, dict(diagnostics)


def main():
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"]:
        raise ValueError("Incomplete quote collection")
    spec = json.loads(SPEC.read_text())
    markets, hashes = catalog()
    events, excluded = prepare(markets)
    if collection["contracts"] != sum(len(event["tickers"]) for event in events):
        raise ValueError("Collection does not cover the admitted rules; resume collection")
    quotes, qhashes, quality = quotes_from_raw(markets)
    orders, predictions, diagnostics = replay(events, markets, quotes, spec)
    later = {event["event"] for event in events[int(0.7 * len(events)) :]}
    results, trades = [], []
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[model] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in spec["slippage_per_entry"]:
                stats, rows = simulate(selected, slippage=slip)
                stats.update(model=model, split=split, slippage=slip)
                results.append(stats)
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "original_ids": [44],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "input_sha256": sorted(set(hashes + qhashes)),
        "events": len(events),
        "targets": [e["target"] for e in events],
        "excluded": excluded,
        "quote_quality": quality,
        "diagnostics": diagnostics,
        "later_event_ids": sorted(later),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
