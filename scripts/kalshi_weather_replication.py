"""Frozen historical replication; adapters are separate from frozen model code."""

import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.collect_weather_replication import END, SOURCE, START
from scripts.kalshi_evidence_suite import load, timestamp
from scripts.kalshi_intraday_weather_replay import (
    NY,
    construct,
    evaluate,
    normals,
    number,
    observations,
)
from scripts.kalshi_weather_consistency import bounds
from scripts.kalshi_weather_model_replay import probability, weather_days
from scripts.kalshi_weather_variant_replay import mean_variance, prepared_days

OUT = Path("reports/kalshi/weather_replication_v1")


def inputs():
    markets, bars, forecasts, variants = {}, defaultdict(dict), {}, {}
    obs, _ = observations()
    hashes, invalid = [], defaultdict(int)
    for payload, meta in RawStore().iter_records(SOURCE):
        hashes.append(meta["sha256"])
        if meta.get("http_status", 200) != 200:
            invalid["http_error"] += 1
            continue
        kind = meta["kind"]
        if kind == "observations":
            grouped = defaultdict(dict)
            for row in csv.DictReader(io.StringIO(payload.decode())):
                if row["station"] != "NYC":
                    continue
                valid = datetime.fromisoformat(row["valid"]).replace(tzinfo=UTC)
                temp = number(row["tmpf"])
                if temp is None or not -30 <= temp <= 130:
                    continue
                ts = int(valid.timestamp())
                grouped[valid.astimezone(NY).date().isoformat()][ts] = {
                    "ts": ts,
                    "temp": temp,
                    "dewpoint": number(row.get("dwpf")),
                    "wind": number(row.get("sknt")),
                    "direction": number(row.get("drct")),
                }
            obs.update(
                {day: sorted(rows.values(), key=lambda r: r["ts"]) for day, rows in grouped.items()}
            )
            continue
        doc = json.loads(payload)
        if kind == "markets":
            markets.update({m["ticker"]: m for m in doc["markets"]})
        elif kind == "candles":
            bars[meta["ticker"]].update({b["end_period_ts"]: b for b in doc["candlesticks"]})
        elif kind == "forecast":
            if meta["variant"] == "gfs_prior12":
                forecasts[meta["target_date"]] = doc["data"]
            else:
                variants[(meta["target_date"], meta["variant"])] = doc["data"]
    usable, quotes = {}, {}
    for ticker, candles in bars.items():
        m = markets[ticker]
        opened, closed, settled = (
            timestamp(m.get(k)) for k in ("open_time", "close_time", "settlement_ts")
        )
        if None in (opened, closed, settled) or m.get("result") not in ("yes", "no"):
            invalid["metadata"] += 1
            continue
        q = {}
        for ts, b in sorted(candles.items()):
            try:
                bid = float(b["yes_bid"].get("close_dollars", b["yes_bid"].get("close")))
                ask = float(b["yes_ask"].get("close_dollars", b["yes_ask"].get("close")))
                vol = float(b.get("volume_fp", b.get("volume")) or 0)
                if not (
                    0 < bid <= ask < 1
                    and ask - bid <= 0.05
                    and vol > 0
                    and opened <= ts < min(closed, settled)
                ):
                    invalid["ineligible_quote"] += 1
                    continue
                q[ts] = bid, ask, vol
            except (ValueError, TypeError, KeyError):
                invalid["missing_quote"] += 1
        if q:
            usable[ticker], quotes[ticker] = m, q
    for payload, meta in RawStore().iter_records("iem"):
        forecasts[meta["target_date"]] = json.loads(payload)["data"]
    for payload, meta in RawStore().iter_records("iem_forecast_variants"):
        if meta.get("http_status", 200) == 200:
            variants[(meta["target_date"], meta["variant"])] = json.loads(payload)["data"]
    return usable, quotes, forecasts, variants, obs, hashes, dict(invalid)


def main():
    collection = json.loads((OUT / "collection.json").read_text())
    if collection["source"] != SOURCE or any(
        len(dates) != 60 for dates in collection["dates"].values()
    ):
        raise ValueError("Incomplete replication collection; do not score a partial run")
    manifest = json.loads(
        Path("experiments/specs/weather_replication_2026_oct_dec_v1.dependencies.json").read_text()
    )
    for path, expected in {
        **manifest["plan_sha256"],
        **manifest["strategy_dependency_sha256"],
    }.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen dependency changed: {path}")
    newm, newq, forecasts, variants, obs, hashes, quality = inputs()
    oldm, oldq, _, _ = load(("kalshi", "kalshi_low_nyc", "kalshi_low_nyc_all_brackets"))
    markets, quotes = oldm | newm, oldq | newq
    days = prepared_days(markets, forecasts, variants)
    start, end = START.date().isoformat(), END.date().isoformat()
    target = lambda day: start <= day["target"] <= end
    orders, predictions = defaultdict(list), []
    for lag in (6, 12):
        for day in days:
            if not target(day):
                continue
            decision = day["runtime"] + (12 + lag) * 3600
            entry = decision + 3600
            train = [r for r in days if r["resolved"] < decision and r["runtime"] < day["runtime"]]
            for model in ("forecast_update", "prior_at_update_time"):
                estimate = mean_variance(day, train, model)
                if estimate is None:
                    continue
                mean, sigma, n = estimate
                name = f"{model}:lag{lag}h"
                major = abs(day["update"] - day["forecast"]) >= 2
                options = []
                for t in day["tickers"]:
                    if entry not in quotes[t] or entry >= timestamp(markets[t]["close_time"]):
                        continue
                    bid, ask, _ = quotes[t][entry]
                    p = probability(bounds(markets[t]["rules_primary"]), mean, sigma)
                    predictions.append(
                        {
                            "model": name,
                            "event": day["event"],
                            "ticker": t,
                            "decision": decision,
                            "entry": entry,
                            "p": p,
                            "bid": bid,
                            "ask": ask,
                            "outcome": int(markets[t]["result"] == "yes"),
                            "training_days": n,
                            "major_update": major,
                        }
                    )
                    if major:
                        for side, price, winp in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                            edge = winp - price - fee(price)
                            if edge >= 0.05:
                                options.append((edge, t, side, price, winp))
                if options:
                    _, t, side, price, winp = max(options, key=lambda o: (o[0], o[1], o[2]))
                    orders[name].append(
                        Order(
                            name,
                            day["event"],
                            entry,
                            timestamp(markets[t]["settlement_ts"]),
                            (Leg(t, side, price, float(markets[t]["result"] == side)),),
                            forecast_win_probability=winp,
                        )
                    )
    lowdays = weather_days(markets, forecasts, series_prefix="KXLOWTNYC", statistic="min")
    normal, _ = normals()
    rows = construct(lowdays, obs, normal, 30, "low")
    loworders, lowpred, diagnostics = evaluate(rows, markets, quotes, 30, "low")
    targetevents = {d["event"] for d in lowdays if target(d)}
    for name in ("low:intraday_ridge:lag30m", "low:observed_gap:lag30m"):
        orders[name] = [o for o in loworders[name] if o.event in targetevents]
        predictions.extend(p for p in lowpred if p["model"] == name and p["event"] in targetevents)
    results, trades = [], []
    for name in (
        "forecast_update:lag6h",
        "prior_at_update_time:lag6h",
        "forecast_update:lag12h",
        "prior_at_update_time:lag12h",
        "low:intraday_ridge:lag30m",
        "low:observed_gap:lag30m",
    ):
        for slip in (0, 0.01, 0.02):
            stats, filled = simulate(orders[name], slippage=slip)
            stats.update(model=name, split="frozen_historical_replication", slippage=slip)
            results.append(stats)
            if slip == 0:
                trades.extend(dict(r, split="frozen_historical_replication") for r in filled)
    summary = {
        "scope": "Frozen historical replication, not prospective untouched holdout; candle fills hypothetical",
        "dependencies": manifest,
        "market_quality": quality,
        "input_sha256": hashes,
        "high_dates": [d["target"] for d in days if target(d)],
        "low_dates": [d["target"] for d in rows if target(d)],
        "diagnostics": diagnostics,
        "parameters_retuned": False,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [
        ("manifest", summary),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
