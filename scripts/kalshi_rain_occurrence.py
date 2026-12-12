"""Original #32 single-MOS occurrence proxy with matched causal controls."""

import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/rain_occurrence_v1")
SPEC = Path("experiments/specs/rain_occurrence_v1.json")
QUOTES = "kalshi_rain_candles_v1"
FORECASTS = "iem_rain_occurrence_v1"
NY = ZoneInfo("America/New_York")


def catalog():
    markets = {}
    hashes = []
    for payload, meta in RawStore().iter_records("kalshi_rain_catalog_v1"):
        hashes.append(meta["sha256"])
        for market in json.loads(payload)["markets"]:
            if market["ticker"].startswith("KXRAIN-") and market["ticker"].endswith("-NYC"):
                markets[market["ticker"]] = market
    return markets, hashes


def prepare(markets, spec):
    days = []
    excluded = defaultdict(int)
    for ticker, m in sorted(markets.items()):
        try:
            target = datetime.strptime(m["event_ticker"].split("-")[1], "%y%b%d").date()
            if not spec["target_dates"][0] <= target.isoformat() <= spec["target_dates"][1]:
                continue
            match = re.fullmatch(
                r"If the total precipitation at CLINYC in New York City in ([A-Za-z]+ \d{1,2}, \d{4}) is strictly greater than 0 inches, then the market resolves to Yes\.",
                " ".join(m.get("rules_primary", "").split()),
            )
            if not match or datetime.strptime(match[1], "%b %d, %Y").date() != target:
                excluded["unsupported_or_mismatched_rule"] += 1
                continue
            value = m.get("expiration_value")
            actual = 0.0 if value == "T" else float(value)
            if (
                not np.isfinite(actual)
                or actual < 0
                or m.get("result") not in ("yes", "no")
                or (actual > 0) != (m["result"] == "yes")
            ):
                excluded["inconsistent_label"] += 1
                continue
            runtime = int(
                (
                    datetime.combine(target, datetime.min.time(), tzinfo=UTC) - timedelta(hours=12)
                ).timestamp()
            )
            decision = int(
                datetime.combine(target, datetime.min.time(), tzinfo=NY).replace(hour=6).timestamp()
            )
            days.append(
                {
                    "ticker": ticker,
                    "event": m["event_ticker"],
                    "target": target.isoformat(),
                    "runtime": runtime,
                    "decision": decision,
                    "entry": decision + 3600,
                    "resolved": timestamp(m["settlement_ts"]),
                    "y": int(actual > 0),
                }
            )
        except (TypeError, ValueError, KeyError, IndexError):
            excluded["invalid_metadata"] += 1
    if len({r["target"] for r in days}) != len(days):
        raise ValueError("Duplicate target dates")
    return sorted(days, key=lambda r: r["target"]), dict(excluded)


def issued_forecasts():
    forecasts = {}
    hashes = []
    for source in ("iem", "weather_replication_2026_oct_dec", FORECASTS):
        for payload, meta in RawStore().iter_records(source):
            if source == "weather_replication_2026_oct_dec" and (
                meta.get("kind") != "forecast" or meta.get("variant") != "gfs_prior12"
            ):
                continue
            hashes.append(meta["sha256"])
            if meta.get("http_status", 200) != 200:
                continue
            forecasts[meta["target_date"]] = json.loads(payload)["data"]
    return forecasts, hashes


def raw_probability(day, rows):
    target = datetime.fromisoformat(day["target"]).replace(tzinfo=UTC)
    required = {int((target + timedelta(hours=h)).timestamp()) for h in (6, 12, 18, 24, 30)}
    values = {}
    for row in rows:
        if row.get("station") != "KNYC" or row.get("model") != "GFS":
            continue
        if row.get("p06") is None:
            continue
        run = int(datetime.fromisoformat(row["runtime_utc"]).replace(tzinfo=UTC).timestamp())
        valid = int(datetime.fromisoformat(row["ftime_utc"]).replace(tzinfo=UTC).timestamp())
        if run != day["runtime"] or valid not in required:
            continue
        p = float(row["p06"]) / 100
        if not np.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("Invalid P06 percent")
        if valid in values and values[valid] != p:
            raise ValueError("Conflicting forecast period")
        values[valid] = p
    if set(values) != required:
        return None
    return 1 - math.prod(1 - p for p in values.values())


def calibrated_probabilities(day, rows, spec):
    history = [r for r in rows if r["resolved"] < day["decision"] and r["target"] < day["target"]]
    wet = sum(r["y"] for r in history)
    if (
        len(history) < spec["minimum_training_days"]
        or min(wet, len(history) - wet) < spec["minimum_training_examples_each_class"]
    ):
        return None

    def logit(p):
        p = np.clip(p, 1e-6, 1 - 1e-6)
        return float(np.log(p / (1 - p)))

    fit = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
    fit.fit([[logit(r["raw_p"])] for r in history], [r["y"] for r in history])
    p = float(fit.predict_proba([[logit(day["raw_p"])]])[0, 1])
    return {
        "past_calibrated_pop": p,
        "raw_union_control": day["raw_p"],
        "climatology_control": (wet + 1) / (len(history) + 2),
    }, len(history)


def quotes(markets):
    result = defaultdict(dict)
    hashes = []
    excluded = defaultdict(int)
    for payload, meta in RawStore().iter_records(QUOTES):
        hashes.append(meta["sha256"])
        if meta.get("kind") != "candles":
            continue
        ticker = meta["ticker"]
        m = markets[ticker]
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
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                ):
                    excluded["ineligible_quote"] += 1
                    continue
                result[ticker][ts] = bid, ask, volume
            except (ValueError, TypeError, KeyError):
                excluded["missing_quote"] += 1
    return result, hashes, dict(excluded)


def main():
    spec = json.loads(SPEC.read_text())
    markets, mhashes = catalog()
    days, excluded = prepare(markets, spec)
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != len(days):
        raise ValueError("Incomplete collection")
    forecasts, fhashes = issued_forecasts()
    prepared = []
    missing = []
    for day in days:
        p = raw_probability(day, forecasts.get(day["target"], []))
        if p is None:
            missing.append(day["target"])
        else:
            prepared.append(dict(day, raw_p=p))
    q, qhashes, quality = quotes(markets)
    orders = defaultdict(list)
    predictions = []
    diagnostics = defaultdict(int)
    for day in prepared:
        estimate = calibrated_probabilities(day, prepared, spec)
        if estimate is None:
            diagnostics["insufficient_older_resolved_class_examples"] += 1
            continue
        ticker = day["ticker"]
        if day["entry"] not in q.get(ticker, {}):
            diagnostics["missing_exact_entry_quote"] += 1
            continue
        probs, n = estimate
        bid, ask, _ = q[ticker][day["entry"]]
        for model, p in probs.items():
            predictions.append(
                {
                    "model": model,
                    "event": day["event"],
                    "ticker": ticker,
                    "decision": day["decision"],
                    "entry": day["entry"],
                    "p": p,
                    "raw_p": day["raw_p"],
                    "bid": bid,
                    "ask": ask,
                    "outcome": day["y"],
                    "training_days": n,
                }
            )
            options = []
            for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                edge = winp - price - fee(price)
                if edge >= spec["minimum_net_edge"]:
                    options.append((edge, side, price, winp))
            if options:
                _, side, price, winp = max(options)
                orders[model].append(
                    Order(
                        model,
                        day["event"],
                        day["entry"],
                        day["resolved"],
                        (Leg(ticker, side, price, float(markets[ticker]["result"] == side)),),
                        forecast_win_probability=winp,
                    )
                )
    later = {d["event"] for d in days[int(0.7 * len(days)) :]}
    results = []
    trades = []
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
                    trades.extend(dict(row, split=split) for row in rows)
    manifest = {
        "original_ids": [32],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "catalog_days": len(days),
        "forecast_days": len(prepared),
        "missing_forecast_dates": missing,
        "excluded": excluded,
        "quote_quality": quality,
        "diagnostics": dict(diagnostics),
        "input_raw_sha256": mhashes + fhashes + qhashes,
        "later_event_ids": sorted(later),
    }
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
