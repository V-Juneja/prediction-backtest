"""Quarter-end GDPNow proxy with prior-release-only calibration and controls."""

import hashlib
import itertools
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.audit_gdp_contracts import audit, headline
from scripts.kalshi_evidence_suite import timestamp

OUT = Path("reports/kalshi/gdpnow_v1")
SPEC = Path("experiments/specs/gdpnow_v1.json")
CANDLES = "kalshi_gdpnow_candles_v1"


def decision(target):
    year, q = int(target[:4]), int(target[-1])
    return int(datetime(year + (q == 4), 1 if q == 4 else q * 3 + 1, 1, 12, tzinfo=UTC).timestamp())


def catalog():
    markets, hashes = {}, []
    for payload, meta in RawStore().iter_records("kalshi_economics_research_v1"):
        hashes.append(meta["sha256"])
        for m in json.loads(payload)["markets"]:
            if m["ticker"].split("-")[0] in ("GDP", "KXGDP"):
                markets[m["ticker"]] = m
    return markets, hashes


def prepare(markets, data):
    definitions = json.loads((OUT / "event_definitions.json").read_text())
    audits = audit(markets, definitions, data["releases"])
    return sorted(
        [
            {
                "event": r["event"],
                "target": r["target"],
                "decision": decision(r["target"]),
                "tickers": [(m["ticker"], float(m["threshold"])) for m in r["admitted"]],
            }
            for r in audits
            if r["admitted"]
        ],
        key=lambda r: r["target"],
    )


def training_rows(data):
    from zoneinfo import ZoneInfo

    corrections = json.loads(Path("experiments/specs/gdpnow_release_dates_v1.json").read_text())
    rows = []
    for r in data["releases"]:
        target = r["target"]
        date = corrections.get(target, {}).get("date", r["publication_date"])
        release = datetime.fromisoformat(date).replace(
            hour=8, minute=30, tzinfo=ZoneInfo("America/New_York")
        )
        cutoff = decision(target)
        updates = [
            f
            for f in data["forecasts"]
            if f["target"] == target and timestamp(f["available_assumed"]) <= cutoff
        ]
        if not updates:
            continue
        latest = max(updates, key=lambda f: f["date"])
        rows.append(
            {
                "target": target,
                "decision": cutoff,
                "actual": float(headline(r["advance_saar_percent"])),
                "forecast": latest["forecast_saar_percent"],
                "forecast_date": latest["date"],
                "forecast_available": timestamp(latest["available_assumed"]),
                "release_available": int((release + timedelta(days=1)).timestamp()),
            }
        )
    return sorted(rows, key=lambda r: r["target"])


def estimate(event, history, model, spec):
    current = next((r for r in history if r["target"] == event["target"]), None)
    past = [
        r
        for r in history
        if r["target"] < event["target"] and r["release_available"] < event["decision"]
    ]
    n = spec["lookback_quarters"]
    if current is None or len(past) < n + 1:
        return None
    indices = [int(r["target"][:4]) * 4 + int(r["target"][-1]) for r in past[-n - 1 :]]
    if any(b - a != 1 for a, b in itertools.pairwise(indices)):
        return None
    recent = past[-n:]
    if model == "gdpnow_bias_corrected":
        errors = np.array([r["actual"] - r["forecast"] for r in recent])
        base = current["forecast"]
    elif model == "last_advance_control":
        errors = np.diff([r["actual"] for r in past[-n - 1 :]])
        base = past[-1]["actual"]
    else:
        raise ValueError("Unknown GDP model")
    return (
        base + float(errors.mean()),
        max(spec["minimum_sigma_percentage_points"], float(errors.std(ddof=1))),
        [r["target"] for r in recent],
    )


def quotes_from_raw(markets):
    quotes, hashes = defaultdict(dict), []
    invalid = defaultdict(int)
    for payload, meta in RawStore().iter_records(CANDLES):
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
                    and ask - bid <= 0.05
                    and volume > 0
                    and timestamp(m["open_time"])
                    <= ts
                    < min(timestamp(m["close_time"]), timestamp(m["settlement_ts"]))
                    and meta["params"]["start_ts"] <= ts <= meta["params"]["end_ts"]
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                if ts in quotes[ticker] and quotes[ticker][ts] != (bid, ask):
                    raise RuntimeError("Conflicting cached quotes")
                quotes[ticker][ts] = bid, ask
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
    return quotes, hashes, dict(invalid)


def replay(events, markets, quotes, history, spec):
    orders, predictions = defaultdict(list), []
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
            diagnostics["no_entry_quotes"] += 1
            continue
        entry = times[0]
        for model in spec["models"]:
            parameters = estimate(event, history, model, spec)
            if parameters is None:
                diagnostics[model + ":insufficient_history"] += 1
                continue
            mean, sigma, targets = parameters
            options = []
            for ticker, threshold in event["tickers"]:
                if entry not in quotes.get(ticker, {}):
                    continue
                bid, ask = quotes[ticker][entry]
                p = float(norm.sf((threshold + 0.05 - mean) / sigma))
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
                        "training_targets": targets,
                    }
                )
                for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = winp - price - fee(price)
                    if edge >= spec["minimum_net_edge"]:
                        options.append((edge, ticker, side, price, winp))
            if options:
                _, ticker, side, price, winp = max(options)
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
    spec = json.loads(SPEC.read_text())
    data = json.loads(Path("data/derived/gdpnow_v1/workbook.json").read_text())
    markets, hashes = catalog()
    events = prepare(markets, data)
    collection = json.loads((OUT / "collection.json").read_text())
    if not collection["complete"] or collection["contracts"] != sum(
        len(e["tickers"]) for e in events
    ):
        raise ValueError("Incomplete collection")
    quotes, qhashes, quality = quotes_from_raw(markets)
    history = training_rows(data)
    orders, predictions, diagnostics = replay(events, markets, quotes, history, spec)
    later = {e["event"] for e in events[int(0.7 * len(events)) :]}
    results, trades = [], []
    for model in spec["models"]:
        for split in ("development", "later_evaluation"):
            selected = [
                o for o in orders[model] if (o.event in later) == (split == "later_evaluation")
            ]
            for slip in spec["slippage_per_entry"]:
                stats, rows = simulate(selected, slippage=slip)
                results.append(dict(stats, model=model, split=split, slippage=slip))
                if slip == 0:
                    trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "original_ids": [45],
        "scope": spec["scope"],
        "spec": spec,
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
        "input_sha256": sorted(set(hashes + qhashes + [data["raw_sha256"]])),
        "events": len(events),
        "targets": [e["target"] for e in events],
        "quote_quality": quality,
        "diagnostics": diagnostics,
        "later_event_ids": sorted(later),
        "supporting_file_sha256": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                Path("data/derived/gdpnow_v1/workbook.json"),
                OUT / "event_definitions.json",
                Path("experiments/specs/gdpnow_release_dates_v1.json"),
                Path("scripts/kalshi_gdpnow_replay.py"),
                Path("scripts/extract_gdpnow_workbook.py"),
                Path("scripts/audit_gdp_contracts.py"),
            )
        },
    }
    for name, value in [
        ("results", results),
        ("trades", trades),
        ("predictions", predictions),
        ("manifest", manifest),
        ("training_rows", history),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
