"""Original #26/#36/#37: ensemble, forecast-update and disagreement proxies.

Uses archived GFS/NAM point forecasts and prior resolved errors. Model runtime
plus 6h/12h lags is an availability sensitivity, not an original receipt audit.
"""

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from sklearn.linear_model import LinearRegression

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, load, timestamp
from scripts.kalshi_weather_consistency import bounds
from scripts.kalshi_weather_model_replay import probability, weather_days

OUT = Path("reports/kalshi/weather_variant_replay_v1")
NY = ZoneInfo("America/New_York")


def forecast_max(rows, target, expected_runtime):
    vals = []
    for row in rows:
        if row.get("tmp") is None:
            continue
        run = datetime.fromisoformat(row["runtime_utc"]).replace(tzinfo=UTC)
        valid = datetime.fromisoformat(row["ftime_utc"]).replace(tzinfo=UTC)
        if (
            int(run.timestamp()) == expected_runtime
            and valid.astimezone(NY).date().isoformat() == target
        ):
            vals.append(float(row["tmp"]))
    return max(vals) if vals else None


def prepared_days(markets, forecasts, variants):
    days = weather_days(markets, forecasts)
    for day in days:
        day["nam"] = forecast_max(
            variants.get((day["target"], "nam_prior12"), []), day["target"], day["runtime"]
        )
        day["update"] = forecast_max(
            variants.get((day["target"], "gfs_current00"), []),
            day["target"],
            day["runtime"] + 12 * 3600,
        )
    return days


def mean_variance(day, train, model):
    if model in ("ensemble", "disagreement"):
        good = [r for r in train if r["nam"] is not None]
        if day["nam"] is None or len(good) < 30:
            return None
        point = (day["forecast"] + day["nam"]) / 2
        errors = np.array([r["actual"] - (r["forecast"] + r["nam"]) / 2 for r in good])
        bias = float(errors.mean())
        variance = max(1.0, float(errors.var(ddof=1)) * (1 + 1 / len(errors)))
        if model == "disagreement":
            x = np.array([[abs(r["forecast"] - r["nam"]) ** 2] for r in good])
            y = (errors - bias) ** 2
            fit = LinearRegression(positive=True).fit(x, y)
            variance = max(
                1.0,
                float(fit.predict([[abs(day["forecast"] - day["nam"]) ** 2]])[0])
                * len(good)
                / (len(good) - 2),
            )
        return point + bias, np.sqrt(variance), len(good)
    field = "update" if model == "forecast_update" else "forecast"
    good = [r for r in train if r["update"] is not None]
    if day["update"] is None or len(good) < 30:
        return None
    point = day[field]
    errors = np.array([r["actual"] - r[field] for r in good])
    return (
        point + float(errors.mean()),
        max(1.0, float(errors.std(ddof=1)) * np.sqrt(1 + 1 / len(errors))),
        len(good),
    )


def main():
    markets, quotes, _quality, market_hashes = load()
    forecasts = {}
    variants = {}
    forecast_hashes = []
    missing = []
    for payload, meta in RawStore().iter_records("iem"):
        forecasts[meta["target_date"]] = json.loads(payload)["data"]
        forecast_hashes.append(meta["sha256"])
    for payload, meta in RawStore().iter_records("iem_forecast_variants"):
        forecast_hashes.append(meta["sha256"])
        if meta.get("http_status", 200) != 200:
            missing.append([meta["target_date"], meta["variant"], meta["http_status"]])
            continue
        variants[(meta["target_date"], meta["variant"])] = json.loads(payload)["data"]
    days = prepared_days(markets, forecasts, variants)
    later = {r["event"] for r in days[int(0.7 * len(days)) :]}
    predictions = []
    orders = defaultdict(list)
    diagnostics = defaultdict(int)
    for lag in (6, 12):
        for day in days:
            for model in ("ensemble", "disagreement", "prior_at_update_time", "forecast_update"):
                decision = (
                    day["runtime"]
                    + (lag if model in ("ensemble", "disagreement") else 12 + lag) * 3600
                )
                entry = decision + 3600
                train = [
                    r for r in days if r["resolved"] < decision and r["runtime"] < day["runtime"]
                ]
                estimate = mean_variance(day, train, model)
                name = f"{model}:lag{lag}h"
                if estimate is None:
                    diagnostics[name + ":missing_input_or_training"] += 1
                    continue
                mean, sigma, n = estimate
                options = []
                major = (
                    model in ("prior_at_update_time", "forecast_update")
                    and day["update"] is not None
                    and abs(day["update"] - day["forecast"]) >= 2
                )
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
                            "mean": mean,
                            "sigma": sigma,
                            "gfs_prior": day["forecast"],
                            "nam_prior": day["nam"],
                            "gfs_update": day["update"]
                            if model in ("prior_at_update_time", "forecast_update")
                            else None,
                            "major_update": bool(major),
                        }
                    )
                    if model in ("prior_at_update_time", "forecast_update") and not major:
                        continue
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
    results = []
    trades = []
    for lag in (6, 12):
        for model in ("ensemble", "disagreement", "prior_at_update_time", "forecast_update"):
            name = f"{model}:lag{lag}h"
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
                        trades.extend(dict(r, split=split) for r in rows)
    manifest = {
        "scope": "Exploratory two-model MOS ensemble, forecast-update and disagreement-conditioned variance proxies; no verified issue-time or execution proof",
        "original_ids": [26, 36, 37],
        "later_event_ids": sorted(later),
        "days": len(days),
        "diagnostics": dict(diagnostics),
        "missing_runs": missing,
        "market_sha256": market_hashes,
        "forecast_sha256": sorted(set(forecast_hashes)),
        "parameters": {
            "availability_lags_hours": [6, 12],
            "entry_delay_hours": 1,
            "minimum_training_days": 30,
            "major_update_F": 2,
            "minimum_sigma_F": 1,
            "minimum_net_edge": 0.05,
        },
        "caveats": [
            "Runtime is not original receipt time; lags are sensitivities",
            "GFS/NAM maxima of three-hour point forecasts are proxies for daily high",
            "Normal error distribution and variance regression require calibration validation, not assumed skill",
            "Missing runs remain missing; no replacement issuance is borrowed",
            "Threshold and model comparisons are exploratory, with unadjusted dependent-event intervals",
            "No historical depth or actual fill proof",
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
                "days": len(days),
                "forecast_rows": len(predictions),
                "missing_runs": missing,
                "later_results": [
                    r for r in results if r["split"] == "later_evaluation" and r["slippage"] == 0
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
