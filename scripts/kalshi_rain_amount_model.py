"""Causal empirical rain-amount survival models using categorical MOS inputs."""

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np

from pp.data.store import RawStore
from scripts.audit_rain_amount_inputs import OUT
from scripts.collect_rain_amount_forecasts import SOURCE

SPEC = Path("experiments/specs/rain_amount_v1.json")


def stamp(value):
    dt = datetime.fromisoformat(value)
    return int((dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)).timestamp())


def features(day, rows):
    if day["runtime"] + 6 * 3600 > day["decision"]:
        return None
    target = datetime.fromisoformat(day["target"]).replace(tzinfo=UTC)
    required = [int((target + timedelta(hours=h)).timestamp()) for h in (6, 12, 18, 24, 30)]
    periods = {}
    for row in rows:
        if row.get("station") != "KNYC" or row.get("model") != "GFS":
            continue
        if stamp(row["runtime_utc"]) != day["runtime"]:
            continue
        valid = stamp(row["ftime_utc"])
        if valid not in required or row.get("q06") is None or row.get("p06") is None:
            continue
        q, p = float(row["q06"]), float(row["p06"])
        if not (
            math.isfinite(q)
            and q.is_integer()
            and 0 <= q <= 5
            and math.isfinite(p)
            and 0 <= p <= 100
        ):
            return None
        value = q, p / 100
        if valid in periods and periods[valid] != value:
            raise ValueError("Conflicting quantitative forecast period")
        periods[valid] = value
    if set(periods) != set(required):
        return None
    return [periods[t][0] for t in required] + [periods[t][1] for t in required]


def estimate(day, rows, threshold, model, spec):
    history = sorted(
        (
            r
            for r in rows
            if r["target"] < day["target"]
            and r["resolved"] < day["decision"]
            and r.get("features") is not None
        ),
        key=lambda r: r["target"],
    )[-spec["maximum_training_days"] :]
    if day.get("features") is None or len(history) < spec["minimum_training_days"]:
        return None
    exceed = np.array([float(r["amount"]) > float(threshold) for r in history], dtype=float)
    climo = float(exceed.mean())
    if model == "historical_amount_control":
        return climo, [r["target"] for r in history]
    if model not in ("qpf_pop_neighbors", "pop_only_neighbors"):
        raise ValueError("Unknown amount model")
    start = 5 if model == "pop_only_neighbors" else 0
    x = np.array([r["features"][start:] for r in history], dtype=float)
    query = np.array(day["features"][start:], dtype=float)
    scale = np.maximum(x.std(axis=0), 0.1)
    distances = np.sum(((x - query) / scale) ** 2, axis=1)
    selected = np.argsort(distances, kind="stable")[: spec["neighbors"]]
    weight = spec["climatology_shrinkage_observations"]
    p = (float(exceed[selected].sum()) + weight * climo) / (len(selected) + weight)
    return p, [history[i]["target"] for i in selected]


def load_days():
    days = json.loads((OUT / "input_audit.json").read_text())["days"]
    cached = {}
    for payload, meta in RawStore().iter_records(SOURCE):
        if meta.get("http_status", 200) != 200:
            cached[meta["target_date"]] = []
        else:
            cached[meta["target_date"]] = json.loads(payload)["data"]
    missing = []
    for day in days:
        day["features"] = features(day, cached.get(day["target"], []))
        if day["features"] is None:
            missing.append(day["target"])
    return days, missing


def main():
    days, missing = load_days()
    result = {
        "days": days,
        "missing_features": missing,
        "feature_definition": "Five surrounding Q06 categorical values, followed by five P06 fractions; no Q06-to-inch conversion",
    }
    (OUT / "forecast_features.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "days": len(days),
                "complete_features": len(days) - len(missing),
                "missing": len(missing),
            }
        )
    )


if __name__ == "__main__":
    main()
