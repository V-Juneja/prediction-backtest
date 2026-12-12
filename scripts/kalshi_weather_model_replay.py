"""Weather forecast-error models on official settlement values, walk forward.

Research proxies for original #27 (station error correction), #30 (brackets),
#31 (integer settlement boundaries). Model initialization is not publication:
6h and 12h availability lags are sensitivities, not verified release timestamps.
"""

import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, load, timestamp
from scripts.kalshi_weather_consistency import bounds

OUT = Path("reports/kalshi/weather_model_replay_v1")


def weather_days(markets, forecasts, series_prefix="KXHIGHNY", statistic="max"):
    """Collect historical labels separately; never use current labels as features."""
    groups = defaultdict(list)
    for t, m in markets.items():
        if t.startswith(series_prefix + "-"):
            groups[m["event_ticker"]].append(t)
    days = []
    for event, tickers in sorted(groups.items()):
        try:
            target = datetime.strptime(event.split("-")[1], "%y%b%d").date()
            runtime = datetime.combine(
                target - timedelta(days=1), datetime.min.time(), tzinfo=UTC
            ) + timedelta(hours=12)
            vals = [
                float(f["tmp"])
                for f in forecasts.get(target.isoformat(), [])
                if f.get("tmp") is not None
                and datetime.fromisoformat(f["runtime_utc"]).replace(tzinfo=UTC) == runtime
                and datetime.fromisoformat(f["ftime_utc"])
                .replace(tzinfo=UTC)
                .astimezone(ZoneInfo("America/New_York"))
                .date()
                == target
            ]
            observed = {float(markets[t]["expiration_value"]) for t in tickers}
            if not vals or len(observed) != 1:
                continue
            actual = observed.pop()
            # Preserve labels but reject settlement values inconsistent with bucket outcome.
            valid = True
            for t in tickers:
                limits = bounds(markets[t].get("rules_primary", ""))
                if limits is None:
                    valid = False
                    break
                lo, hi = limits
                expected = (lo is None or actual >= lo) and (hi is None or actual <= hi)
                if expected != (markets[t]["result"] == "yes"):
                    valid = False
                    break
            if not valid:
                continue
            days.append(
                {
                    "event": event,
                    "target": target.isoformat(),
                    "runtime": int(runtime.timestamp()),
                    "forecast": max(vals) if statistic == "max" else min(vals),
                    "actual": actual,
                    "resolved": max(timestamp(markets[t]["settlement_ts"]) for t in tickers),
                    "tickers": tickers,
                }
            )
        except (ValueError, TypeError, KeyError, IndexError):
            continue
    return sorted(days, key=lambda d: d["runtime"])


def probability(limits, mean, sigma, rounding=True):
    lo, hi = limits
    offset = 0.5 if rounding else 0
    lower = -np.inf if lo is None else lo - offset
    upper = np.inf if hi is None else hi + offset
    return float(np.clip(norm.cdf((upper - mean) / sigma) - norm.cdf((lower - mean) / sigma), 0, 1))


def predict_days(days, markets, quotes, lag_hours=6):
    predictions = []
    orders = defaultdict(list)
    diagnostics = defaultdict(int)
    for day in days:
        decision = day["runtime"] + lag_hours * 3600
        train = [d for d in days if d["resolved"] < decision and d["runtime"] < day["runtime"]]
        if len(train) < 30:
            diagnostics["insufficient_training_days"] += 1
            continue
        residuals = np.array([d["actual"] - d["forecast"] for d in train])
        bias = float(residuals.mean())
        sigma = max(1.0, float(residuals.std(ddof=1)))
        # Enter one hour after forecast decision, as-of quotes at that fixed time.
        entry = decision + 3600
        candidates = []
        for t in day["tickers"]:
            if not entry < timestamp(markets[t]["close_time"]):
                continue
            if entry not in quotes[t]:
                continue
            bid, ask, _ = quotes[t][entry]
            limits = bounds(markets[t]["rules_primary"])
            candidates.append((t, bid, ask, limits))
        if not candidates:
            diagnostics["no_exact_entry_quote"] += 1
            continue
        for model, mean, rounded in [
            ("raw_forecast", day["forecast"], True),
            ("station_bias", day["forecast"] + bias, True),
            ("no_rounding_control", day["forecast"] + bias, False),
        ]:
            key = f"{model}_lag{lag_hours}h"
            options = []
            for t, bid, ask, limits in candidates:
                p = probability(limits, mean, sigma, rounded)
                predictions.append(
                    {
                        "model": key,
                        "event": day["event"],
                        "ticker": t,
                        "decision": decision,
                        "entry": entry,
                        "train_days": len(train),
                        "bias": bias,
                        "sigma": sigma,
                        "forecast": day["forecast"],
                        "p": p,
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[t]["result"] == "yes"),
                        "resolved": timestamp(markets[t]["settlement_ts"]),
                    }
                )
                for side, price, prob in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = prob - price - fee(price)
                    if edge >= 0.05:
                        options.append((edge, t, side, price))
            # Select strongest edge ex ante, never the realized winner.
            if options:
                _, t, side, price = max(options, key=lambda x: (x[0], x[1], x[2]))
                orders[key].append(
                    Order(
                        key,
                        day["event"],
                        entry,
                        timestamp(markets[t]["settlement_ts"]),
                        (Leg(t, side, price, float(markets[t]["result"] == side)),),
                    )
                )
    return predictions, orders, dict(diagnostics)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    markets, quotes, quality, hashes = load()
    forecasts = {}
    forecast_hashes = []
    for payload, meta in RawStore().iter_records("iem"):
        forecasts[meta["target_date"]] = json.loads(payload)["data"]
        forecast_hashes.append(meta["sha256"])
    days = weather_days(markets, forecasts)
    cut = int(0.7 * len(days))
    later = {d["event"] for d in days[cut:]}
    results = []
    predictions = []
    trades = []
    diagnostics = {}
    for lag in (6, 12):
        preds, orders, diag = predict_days(days, markets, quotes, lag)
        predictions.extend(preds)
        diagnostics[str(lag)] = diag
        for model in ("raw_forecast", "station_bias", "no_rounding_control"):
            name = f"{model}_lag{lag}h"
            for split in ("development", "later_evaluation"):
                selected = [
                    o for o in orders[name] if (o.event in later) == (split == "later_evaluation")
                ]
                for slip in (0, 0.01, 0.02):
                    stats, rows = simulate(selected, slippage=slip)
                    stats.update(
                        model=name,
                        split=split,
                        slippage=slip,
                        event_roi_ci_unadjusted=bootstrap(rows),
                    )
                    results.append(stats)
                    if slip == 0:
                        trades.extend(dict(row, split=split) for row in rows)
    manifest = {
        "scope": "exploratory forecast replay; initialization-to-publication lag unverified; no depth or fill proof",
        "weather_days": len(days),
        "later_events": len(later),
        "minimum_train_days": 30,
        "diagnostics": diagnostics,
        "quote_quality": quality,
        "kalshi_input_hashes": hashes,
        "forecast_input_hashes": sorted(set(forecast_hashes)),
        "source": "GFS MOS at KNYC; target is Kalshi Weather Company settlement temperature",
        "note": "Three-hour point-forecast maximum is not a daily-high forecast; historical residual model attempts correction",
    }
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
                "weather_days": len(days),
                "predictions": len(predictions),
                "results": [r for r in results if r["slippage"] == 0],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
