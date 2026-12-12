"""Fixed national poll/economic blend with prior-election residual calibration."""

import csv
import hashlib
import io
import json
import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import t

from pp.data.store import RawStore
from scripts.extract_archived_538_polls import DATA
from scripts.extract_fair_fundamentals import ROOT
from scripts.kalshi_joint_poll_model import aggregate, historical, identity
from scripts.kalshi_poll_model import CYCLES, house_effects

OUT = Path("reports/kalshi/poll_fundamentals_v1")
SPEC = Path("experiments/specs/poll_fundamentals_v1.json")
MODELS = ("quarter_fundamentals_blend", "national_polls_control")


def margin(dem, rep):
    dem, rep = float(dem), float(rep)
    if not all(math.isfinite(v) and 0 <= v <= 100 for v in (dem, rep)) or dem + rep <= 0:
        raise ValueError("Invalid two-party pair")
    return 100 * (dem - rep) / (dem + rep)


def normalized_history():
    rows, source_hash = historical()
    lookup = {}
    for payload, meta in RawStore().iter_records("fivethirtyeight_polls_v1"):
        if meta.get("dataset") != "ratings2023":
            continue
        for r in csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))):
            if r["type_simple"] != "Pres-G" or {r["cand1_party"], r["cand2_party"]} != {
                "DEM",
                "REP",
            }:
                continue
            sign = 1 if r["cand1_party"] == "DEM" else -1
            key = int(r["year"]), r["location"], r["question_id"]
            values = (
                sign * margin(r["cand1_pct"], r["cand2_pct"]),
                sign * margin(r["cand1_actual"], r["cand2_actual"]),
            )
            if key in lookup and lookup[key] != values:
                raise ValueError("Ambiguous historical question pair")
            lookup[key] = values
    for r in rows:
        r["margin"], r["actual"] = lookup[(r["cycle"], r["state"], r["question_id"])]
    return rows, source_hash


def captured_forecast(captures, cutoff):
    eligible = [
        (r["available"], r["prediction_date"], r, c["raw_sha256"])
        for c in captures
        for r in c["rows"]
        if r["available"] <= cutoff
    ]
    if not eligible:
        return None
    _, _, row, sha = max(eligible, key=lambda r: (r[0], r[1]))
    return {**row, "raw_sha256": sha}


def fit(rows, fundamentals):
    forecasts = {r["cycle"]: r for r in fundamentals["historical_ex_ante"]}
    pairs = []
    for cycle in CYCLES:
        polls = [r for r in rows if r["cycle"] == cycle and r["state"] == "US"]
        if not polls or cycle not in forecasts:
            continue
        elections = {r["election_date"] for r in polls}
        actuals = {r["actual"] for r in polls}
        if len(elections) != 1 or max(actuals) - min(actuals) > 0.05:
            raise ValueError("Conflicting prior national outcome/calendar")
        cutoff = (date.fromisoformat(next(iter(elections))) - timedelta(days=1)).isoformat()
        poll = aggregate(polls, cutoff, house_effects(rows, cycle), 3)
        if poll is None:
            continue
        pairs.append(
            {
                "cycle": cycle,
                "poll_margin": poll["margin"],
                "fundamental_margin": 2 * forecasts[cycle]["forecast_share"] - 100,
                "actual_margin": sum(actuals) / len(actuals),
                "house_training_cycles": sorted({r["cycle"] for r in rows if r["cycle"] < cycle}),
            }
        )
    if len(pairs) < 4:
        raise ValueError("Fewer than four paired prior-election calibrations")
    result = {"pairs": pairs, "models": {}}
    for model in MODELS:
        weight = 0.25 if model == MODELS[0] else 0
        errors = np.array(
            [
                r["actual_margin"]
                - ((1 - weight) * r["poll_margin"] + weight * r["fundamental_margin"])
                for r in pairs
            ]
        )
        result["models"][model] = {
            "bias": float(errors.mean()),
            "sigma": max(2, float(errors.std(ddof=1))),
            "df": len(errors) - 1,
            "errors": errors.tolist(),
        }
    return result


def main():
    fundamentals_path = ROOT / "fundamentals.json"
    fundamentals = json.loads(fundamentals_path.read_text())
    rows, history_hash = normalized_history()
    calibration = fit(rows, fundamentals)
    effects = house_effects(rows, 2024)
    polls = json.loads(DATA.read_text())["polls"]
    forecasts = []
    for offset in range(14):
        day = date(2024, 10, 22) + timedelta(days=offset)
        cutoff = int(
            datetime.combine(day, datetime.min.time()).replace(hour=12, tzinfo=UTC).timestamp()
        )
        fundamental = captured_forecast(fundamentals["captures"], cutoff)
        national = [
            dict(p, margin=margin(p["dem_pct"], p["gop_pct"]), pollster=identity(p))
            for p in polls
            if p["state"] == "National" and p["available"] <= cutoff
        ]
        poll = aggregate(national, day.isoformat(), effects, 3)
        if fundamental is None or poll is None:
            continue
        for model in MODELS:
            weight = 0.25 if model == MODELS[0] else 0
            cal = calibration["models"][model]
            raw = (1 - weight) * poll["margin"] + weight * (
                2 * fundamental["democratic_two_party_share"] - 100
            )
            mean = raw + cal["bias"]
            scale = cal["sigma"] * math.sqrt(1 + 1 / len(cal["errors"]))
            forecasts.append(
                {
                    "model": model,
                    "decision": cutoff,
                    "date": day.isoformat(),
                    "p_dem": {"US": float(t.cdf(mean / scale, df=cal["df"]))},
                    "observed_jurisdictions": ["US"],
                    "poll": poll,
                    "fundamental": fundamental,
                    "raw_mean": raw,
                    "mean": mean,
                    "scale": scale,
                    "df": cal["df"],
                }
            )
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in [
        ("calibration", calibration),
        ("forecast_parameters", forecasts),
        (
            "source_manifest",
            {
                "historical_poll_sha256": history_hash,
                "fundamentals_sha256": hashlib.sha256(fundamentals_path.read_bytes()).hexdigest(),
                "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
            },
        ),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(
        json.dumps(
            {
                "paired_cycles": [r["cycle"] for r in calibration["pairs"]],
                "forecasts": len(forecasts),
            }
        )
    )


if __name__ == "__main__":
    main()
