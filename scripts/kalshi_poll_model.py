"""Dated state-poll model with prior-cycle house effects and clustered uncertainty."""

import csv
import io
import json
import math
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import norm

from pp.data.store import RawStore
from scripts.collect_electoral_vote_reports import OUT
from scripts.extract_electoral_vote_polls import DATA

SPEC = Path("experiments/specs/poll_aggregation_v1.json")
ALIASES = Path("experiments/specs/pollster_aliases_v1.json")
STATES = {
    "AZ": "Arizona",
    "CA": "California",
    "GA": "Georgia",
    "MI": "Michigan",
    "NC": "North Carolina",
    "NV": "Nevada",
    "PA": "Pennsylvania",
    "WI": "Wisconsin",
}
CYCLES = (2000, 2004, 2008, 2012, 2016, 2020)
STATE_CODES = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "DC",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
}


def historical():
    sources = [
        (p, m)
        for p, m in RawStore().iter_records("fivethirtyeight_polls_v1")
        if m.get("dataset") == "ratings2023"
    ]
    if len(sources) != 1:
        raise ValueError("Select one historical poll snapshot")
    payload, meta = sources[0]
    rows = []
    for r in csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))):
        if (
            r["type_simple"] != "Pres-G"
            or int(r["year"]) not in CYCLES
            or r["location"] not in STATE_CODES
            or {r["cand1_party"], r["cand2_party"]} != {"DEM", "REP"}
        ):
            continue
        end = datetime.strptime(r["polldate"], "%m/%d/%Y").date()
        election = datetime.strptime(r["electiondate"], "%m/%d/%Y").date()
        if not 0 <= (election - end).days <= 21:
            continue
        sign = 1 if r["cand1_party"] == "DEM" else -1
        margin, actual = sign * float(r["margin_poll"]), sign * float(r["margin_actual"])
        if not all(math.isfinite(v) and abs(v) <= 100 for v in (margin, actual)):
            raise ValueError("Invalid historical margin")
        rows.append(
            {
                "cycle": int(r["year"]),
                "state": r["location"],
                "pollster": r["pollster"],
                "end_date": end.isoformat(),
                "election_date": election.isoformat(),
                "margin": margin,
                "actual": actual,
                "poll_id": r["poll_id"],
                "question_id": r["question_id"],
            }
        )
    return rows, meta["sha256"]


def house_effects(rows, before_cycle):
    errors = defaultdict(list)
    for r in rows:
        if r["cycle"] < before_cycle:
            errors[r["pollster"]].append(r["actual"] - r["margin"])
    return {
        name: {"correction": sum(v) / (len(v) + 20), "polls": len(v)} for name, v in errors.items()
    }


def aggregate(rows, cutoff_date, effects, corrected=True):
    cutoff = date.fromisoformat(cutoff_date)
    grouped = defaultdict(list)
    for r in rows:
        age = (cutoff - date.fromisoformat(r["end_date"])).days
        if 0 <= age <= 21:
            grouped[r["pollster"]].append(r)
    if len(grouped) < 2:
        return None
    total = weighted = 0.0
    members = []
    for name, polls in sorted(grouped.items()):
        latest = max(r["end_date"] for r in polls)
        chosen = [r for r in polls if r["end_date"] == latest]
        # Repeated same-question rows do not multiply a pollster's weight.
        margins = sorted({r["margin"] for r in chosen})
        raw = sum(margins) / len(margins)
        correction = effects.get(name, {}).get("correction", 0) if corrected else 0
        age = (cutoff - date.fromisoformat(latest)).days
        weight = math.exp(-math.log(2) * age / 7)
        weighted += weight * (raw + correction)
        total += weight
        members.append(
            {
                "pollster": name,
                "end_date": latest,
                "raw_margin": raw,
                "correction": correction,
                "weight": weight,
                "source_count": len(chosen),
            }
        )
    return {"margin": weighted / total, "pollsters": len(grouped), "members": members}


def calibration(rows):
    residuals = []
    for cycle in (2008, 2012, 2016, 2020):
        effects = house_effects(rows, cycle)
        groups = defaultdict(list)
        for row in rows:
            if row["cycle"] == cycle:
                groups[row["state"]].append(row)
        for state, polls in sorted(groups.items()):
            dates = {r["election_date"] for r in polls}
            actuals = {r["actual"] for r in polls}
            if len(dates) != 1 or max(actuals) - min(actuals) > 0.05:
                raise ValueError("Historical result/date conflict")
            election = date.fromisoformat(next(iter(dates)))
            agg = aggregate(polls, (election - timedelta(days=1)).isoformat(), effects)
            if agg is None:
                continue
            actual = sum(actuals) / len(actuals)
            residuals.append(
                {
                    "cycle": cycle,
                    "state": state,
                    "actual": actual,
                    "aggregate": agg,
                    "error": actual - agg["margin"],
                    "house_training_cycles": sorted(
                        {r["cycle"] for r in rows if r["cycle"] < cycle}
                    ),
                }
            )
    grouped = defaultdict(list)
    for r in residuals:
        grouped[r["cycle"]].append(r["error"])
    if len(residuals) < 20 or len(grouped) < 3:
        raise ValueError("Insufficient earlier-cycle calibration")
    means = [float(np.mean(v)) for v in grouped.values()]
    state_var = float(np.mean([np.var(v, ddof=1) for v in grouped.values() if len(v) > 1]))
    cycle_var = float(np.var(means, ddof=1))
    return {
        "bias": float(np.mean(means)),
        "sigma": max(3, math.sqrt(state_var + cycle_var)),
        "common_cycle_variance": cycle_var,
        "state_variance": state_var,
        "residuals": residuals,
        "cycles": sorted(grouped),
    }


def asof_polls(polls, state_name, cutoff, aliases):
    return [
        dict(
            p,
            pollster=aliases.get(p["pollster"], p["pollster"]),
            margin=p["dem_pct"] - p["gop_pct"],
        )
        for p in polls
        if p["state"] == state_name and p["available"] <= cutoff
    ]


def main():
    rows, history_hash = historical()
    cal = calibration(rows)
    effects = house_effects(rows, 2024)
    aliases = json.loads(ALIASES.read_text())["aliases"]
    polls = json.loads(DATA.read_text())["polls"]
    forecasts = []
    day, last = date(2024, 10, 22), date(2024, 11, 4)
    while day <= last:
        cutoff = int(
            datetime.combine(day, datetime.min.time()).replace(hour=12, tzinfo=UTC).timestamp()
        )
        for state, label in STATES.items():
            available = asof_polls(polls, label, cutoff, aliases)
            for model, corrected in [
                ("uncorrected_age_weighted_same_sigma", False),
                ("house_corrected_age_weighted", True),
            ]:
                agg = aggregate(available, day.isoformat(), effects, corrected)
                if agg is None:
                    continue
                forecasts.append(
                    {
                        "state": state,
                        "date": day.isoformat(),
                        "decision": cutoff,
                        "model": model,
                        "aggregate": agg,
                        "bias": cal["bias"],
                        "sigma": cal["sigma"],
                        "p_dem": float(norm.cdf((agg["margin"] + cal["bias"]) / cal["sigma"])),
                        "source_poll_keys": [
                            {
                                k: p[k]
                                for k in (
                                    "pollster",
                                    "start_date",
                                    "end_date",
                                    "dem_pct",
                                    "gop_pct",
                                    "report_date",
                                    "available",
                                    "raw_sha256",
                                )
                            }
                            for p in available
                        ],
                    }
                )
        day += timedelta(days=1)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in [
        ("calibration", dict(cal, history_raw_sha256=history_hash)),
        ("house_effects", effects),
        ("forecast_parameters", forecasts),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(
        json.dumps(
            {
                "historical_rows": len(rows),
                "calibration_state_cycles": len(cal["residuals"]),
                "calibration_cycles": cal["cycles"],
                "bias": cal["bias"],
                "sigma": cal["sigma"],
                "forecasts": len(forecasts),
            }
        )
    )


if __name__ == "__main__":
    main()
