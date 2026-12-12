"""Intraday station nowcasts and observation/settlement-gap experiments.

Original ideas 28/29/38/39/40. METAR valid times plus assumed 5/30/90-minute
availability lags are sensitivities, not verified original publication times.
No target-day final temperature or future observation enters a decision.
"""

import csv
import io
import json
from collections import defaultdict
from datetime import UTC, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from scipy.stats import norm
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from pp.data.store import RawStore
from pp.research.replay import Leg, Order, fee, simulate
from scripts.kalshi_evidence_suite import bootstrap, load, timestamp
from scripts.kalshi_weather_consistency import bounds
from scripts.kalshi_weather_model_replay import probability, weather_days

OUT = Path("reports/kalshi/intraday_weather_v2")
NY = ZoneInfo("America/New_York")
FEATURES = (
    "forecast",
    "observed_extreme",
    "latest_temp",
    "trend_3h",
    "dewpoint",
    "wind_speed",
    "wind_sin",
    "wind_cos",
)


def number(value):
    try:
        result = float(value)
        return result if np.isfinite(result) else None
    except (ValueError, TypeError):
        return None


def observations():
    byday = defaultdict(dict)
    hashes = []
    for payload, meta in RawStore().iter_records("iem_asos"):
        hashes.append(meta["sha256"])
        if meta.get("params", {}).get("report_type") != ["3", "4"]:
            raise ValueError("Wrong observation product")
        for row in csv.DictReader(io.StringIO(payload.decode())):
            if row["station"] != "NYC":
                continue
            valid = datetime.fromisoformat(row["valid"]).replace(tzinfo=UTC)
            temp = number(row["tmpf"])
            if temp is None or not -30 <= temp <= 130:
                continue
            parsed = {
                "ts": int(valid.timestamp()),
                "temp": temp,
                "dewpoint": number(row.get("dwpf")),
                "wind": number(row.get("sknt")),
                "direction": number(row.get("drct")),
            }
            byday[valid.astimezone(NY).date().isoformat()][parsed["ts"]] = parsed
    return {
        day: sorted(rows.values(), key=lambda r: r["ts"]) for day, rows in byday.items()
    }, sorted(set(hashes))


def normals():
    values = {}
    hashes = []
    for payload, meta in RawStore().iter_records("noaa_normals"):
        hashes.append(meta["sha256"])
        for row in json.loads(payload):
            values[row["DATE"][-5:]] = {
                "high": float(row["DLY-TMAX-NORMAL"]),
                "low": float(row["DLY-TMIN-NORMAL"]),
            }
    if len(values) < 365:
        raise ValueError("Missing normal calendar")
    return values, sorted(set(hashes))


def asof_features(day, obs, lag_minutes, kind):
    target = datetime.fromisoformat(day["target"]).date()
    hour = 12 if kind == "high" else 6
    decision = int(datetime.combine(target, time(hour), tzinfo=NY).timestamp())
    cutoff = decision - lag_minutes * 60
    start = int(datetime.combine(target, time(0), tzinfo=NY).timestamp())
    available = sorted((r for r in obs if start <= r["ts"] <= cutoff), key=lambda r: r["ts"])
    if len(available) < 3 or available[-1]["ts"] < cutoff - 2 * 3600:
        return None
    latest = available[-1]
    recent = [r for r in available if r["ts"] >= latest["ts"] - 3 * 3600]
    extreme = (max if kind == "high" else min)(r["temp"] for r in available)
    wind = latest["wind"]
    direction = latest["direction"]
    if wind is None or wind < 2 or direction is None:
        regime = "calm_or_unknown"
    else:
        regime = "east_half" if 0 <= direction < 180 else "west_half"
    angle = np.deg2rad(direction) if direction is not None else None
    return {
        "forecast": day["forecast"],
        "observed_extreme": extreme,
        "latest_temp": latest["temp"],
        "trend_3h": latest["temp"] - recent[0]["temp"],
        "dewpoint": latest["dewpoint"] if latest["dewpoint"] is not None else latest["temp"],
        "wind_speed": wind or 0.0,
        "wind_sin": float(np.sin(angle)) if angle is not None else 0.0,
        "wind_cos": float(np.cos(angle)) if angle is not None else 0.0,
        "regime": regime,
        "decision": decision,
        "latest_observation": latest["ts"],
        "observations_used": len(available),
    }


def empirical_probability(limits, samples):
    lo, hi = limits
    low = -np.inf if lo is None else lo - 0.5
    high = np.inf if hi is None else hi + 0.5
    # Coherent Gaussian-kernel empirical distribution; no extra prior per bucket.
    samples = np.asarray(samples, dtype=float)
    return float(np.mean(norm.cdf(high - samples) - norm.cdf(low - samples)))


def construct(days, obs, normals_by_date, lag, kind):
    rows = []
    for day in days:
        features = asof_features(day, obs.get(day["target"], []), lag, kind)
        if features is None:
            continue
        normal = normals_by_date.get(day["target"][5:])
        if normal is None:
            continue
        rows.append(
            dict(day, features=features, normal=normal[kind], decision=features["decision"])
        )
    return sorted(rows, key=lambda r: r["decision"])


def evaluate(rows, markets, quotes, lag, kind):
    orders = defaultdict(list)
    predictions = []
    point_history = defaultdict(list)
    diagnostics = defaultdict(int)
    models = ("intraday_ridge", "observed_gap", "wind_regime", "climatology_blend")
    for row in rows:
        decision = row["decision"]
        entry = decision + 3600
        train = [r for r in rows if r["resolved"] < decision and r["decision"] < decision]
        if len(train) < 30:
            diagnostics["insufficient_train_days"] += 1
            continue
        f = row["features"]
        x = [[r["features"][c] for c in FEATURES] for r in train]
        y = [r["actual"] for r in train]
        ridge = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        ridge.fit(x, y)
        ridge_mean = float(ridge.predict([[f[c] for c in FEATURES]])[0])
        weights = (0.0, 0.25, 0.5, 0.75, 1.0)
        w = min(
            weights,
            key=lambda w: np.mean(
                [(w * r["forecast"] + (1 - w) * r["normal"] - r["actual"]) ** 2 for r in train]
            ),
        )
        climo_mean = w * row["forecast"] + (1 - w) * row["normal"]
        common = [
            (t, quotes[t][entry])
            for t in row["tickers"]
            if entry in quotes[t] and entry < timestamp(markets[t]["close_time"])
        ]
        for model in models:
            name = f"{kind}:{model}:lag{lag}m"
            raw_mean = ridge_mean if model == "intraday_ridge" else climo_mean
            distribution = None
            mean = sigma = None
            ncalib = 0
            if model in ("intraday_ridge", "climatology_blend"):
                prior = [
                    p["actual"] - p["mean"] for p in point_history[name] if p["resolved"] < decision
                ]
                point_history[name].append(
                    {
                        "mean": raw_mean,
                        "actual": row["actual"],
                        "resolved": row["resolved"],
                        "decision": decision,
                    }
                )
                if len(prior) < 20:
                    diagnostics[name + ":calibration_burnin"] += 1
                    continue
                mean = raw_mean + float(np.mean(prior))
                sigma = max(1.0, float(np.std(prior, ddof=1)))
                ncalib = len(prior)
            else:
                peers = (
                    train
                    if model == "observed_gap"
                    else [r for r in train if r["features"]["regime"] == f["regime"]]
                )
                if len(peers) < 20:
                    diagnostics[name + ":insufficient_regime"] += 1
                    continue
                distribution = [
                    f["observed_extreme"] + r["actual"] - r["features"]["observed_extreme"]
                    for r in peers
                ]
                ncalib = len(peers)
            options = []
            for t, (bid, ask, _) in common:
                limits = bounds(markets[t]["rules_primary"])
                p = (
                    empirical_probability(limits, distribution)
                    if distribution is not None
                    else probability(limits, mean, sigma)
                )
                predictions.append(
                    {
                        "model": name,
                        "event": row["event"],
                        "ticker": t,
                        "decision": decision,
                        "entry": entry,
                        "p": p,
                        "bid": bid,
                        "ask": ask,
                        "outcome": int(markets[t]["result"] == "yes"),
                        "resolved": row["resolved"],
                        "train_days": len(train),
                        "calibration_days": ncalib,
                        "regime": f["regime"],
                        "latest_observation": f["latest_observation"],
                        "observed_extreme": f["observed_extreme"],
                        "forecast": f["forecast"],
                        "normal": row["normal"],
                        "forecast_weight": w if model == "climatology_blend" else None,
                    }
                )
                for side, price, prob in [("yes", ask, p), ("no", 1 - bid, 1 - p)]:
                    edge = prob - price - fee(price)
                    if edge >= 0.05:
                        options.append((edge, t, side, price, prob))
            if options:
                _, t, side, price, prob = max(options, key=lambda o: (o[0], o[1], o[2]))
                orders[name].append(
                    Order(
                        name,
                        row["event"],
                        entry,
                        timestamp(markets[t]["settlement_ts"]),
                        (Leg(t, side, price, float(markets[t]["result"] == side)),),
                        forecast_win_probability=prob,
                    )
                )
    return orders, predictions, dict(diagnostics)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    obs, obs_hashes = observations()
    normal, norm_hashes = normals()
    forecasts = {}
    forecast_hashes = []
    for payload, meta in RawStore().iter_records("iem"):
        forecasts[meta["target_date"]] = json.loads(payload)["data"]
        forecast_hashes.append(meta["sha256"])
    results = []
    predictions = []
    trades = []
    profile = []
    diagnostics = {}
    input_hashes = []
    split_events = {}
    for kind, sources, prefix, statistic in [
        ("high", ("kalshi",), "KXHIGHNY", "max"),
        ("low", ("kalshi_low_nyc", "kalshi_low_nyc_all_brackets"), "KXLOWTNYC", "min"),
    ]:
        markets, quotes, quality, hashes = load(sources)
        input_hashes.extend(hashes)
        days = weather_days(markets, forecasts, prefix, statistic)
        later = {r["event"] for r in days[int(0.7 * len(days)) :]}
        split_events[kind] = sorted(later)
        for day in days:
            readings = obs.get(day["target"], [])
            if readings:
                actual_obs = (max if kind == "high" else min)(r["temp"] for r in readings)
                profile.append(
                    {
                        "kind": kind,
                        "target": day["target"],
                        "official_settlement_temperature": day["actual"],
                        "full_day_metar_extreme": actual_obs,
                        "official_minus_metar": day["actual"] - actual_obs,
                    }
                )
        for lag in (5, 30, 90):
            rows = construct(days, obs, normal, lag, kind)
            orders, preds, diag = evaluate(rows, markets, quotes, lag, kind)
            diagnostics[f"{kind}:lag{lag}m"] = {
                "available_days": len(days),
                "feature_days": len(rows),
                "quote_exclusions": quality,
                **diag,
            }
            predictions.extend(preds)
            for model in ("intraday_ridge", "observed_gap", "wind_regime", "climatology_blend"):
                name = f"{kind}:{model}:lag{lag}m"
                for split in ("development", "later_evaluation"):
                    selected = [
                        o
                        for o in orders[name]
                        if (o.event in later) == (split == "later_evaluation")
                    ]
                    for slip in (0, 0.01, 0.02):
                        stats, log = simulate(selected, slippage=slip)
                        stats.update(
                            model=name,
                            split=split,
                            slippage=slip,
                            event_roi_ci_unadjusted=bootstrap(log),
                        )
                        results.append(stats)
                        if slip == 0:
                            trades.extend(dict(r, split=split) for r in log)
    manifest = {
        "scope": "Exploratory intraday nowcasts, climatology blend, wind-regime and observation-gap proxies; no original-publication or executable-fill proof",
        "original_ids": [28, 29, 38, 39, 40],
        "later_event_ids_by_kind": split_events,
        "feature_columns": FEATURES,
        "diagnostics": diagnostics,
        "observation_sha256": obs_hashes,
        "normals_sha256": norm_hashes,
        "forecast_sha256": forecast_hashes,
        "market_sha256": sorted(set(input_hashes)),
        "parameters": {
            "lags_minutes": [5, 30, 90],
            "decision_local_hours": {"high": 12, "low": 6},
            "entry_delay_minutes": 60,
            "minimum_train_days": 30,
            "minimum_prequential_calibration_days": 20,
            "ridge_alpha": 10.0,
            "minimum_sigma_F": 1.0,
            "empirical_kernel_sigma_F": 1.0,
            "climatology_forecast_weight_grid": [0, 0.25, 0.5, 0.75, 1.0],
        },
        "caveats": [
            "Routine/special METAR retrospective valid times, not original receipt times; not delayed 1-minute ASOS data",
            "METAR source is not Weather Company settlement; full-day extremes only enter the source audit",
            "Target-day final temperatures are labels only",
            "Published 1991-2020 normals retrieved in current version; original 2021 file not independently archived",
            "Multiple model/lag comparisons, reused data and unadjusted intervals",
            "Initial low-temperature sample selected one bracket; v2 expands all listed brackets at fixed 07:00 ET entry after underpowered initial screen, without outcome-based selection",
            "Hourly quote prices do not prove available depth or fills",
        ],
    }
    for name, data in [
        ("manifest", manifest),
        ("results", results),
        ("predictions", predictions),
        ("trades", trades),
        ("source_alignment", profile),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(data, indent=2))
    print(
        json.dumps(
            {
                "forecast_rows": len(predictions),
                "source_alignment_days": len(profile),
                "diagnostics": diagnostics,
                "later_results": [
                    r for r in results if r["split"] == "later_evaluation" and r["slippage"] == 0
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
