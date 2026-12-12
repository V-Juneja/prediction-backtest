"""Joint Gaussian national/state popular-vote margins with older-cycle error fitting."""

import csv
import io
import json
import math
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import numpy as np
from scipy.integrate import quad
from scipy.stats import norm

from pp.data.store import RawStore
from scripts.extract_archived_538_polls import DATA, OUT
from scripts.kalshi_poll_model import CYCLES, STATE_CODES, house_effects

SPEC = Path("experiments/specs/joint_poll_v1.json")


def identity(r):
    return "rating:" + r["rating_id"] if r.get("rating_id") else "name:" + r["pollster"]


def historical():
    records = [
        (p, m)
        for p, m in RawStore().iter_records("fivethirtyeight_polls_v1")
        if m.get("dataset") == "ratings2023"
    ]
    if len(records) != 1:
        raise ValueError("Select one older-cycle source")
    payload, meta = records[0]
    rows = []
    for r in csv.DictReader(io.StringIO(payload.decode("utf-8-sig"))):
        if (
            r["type_simple"] != "Pres-G"
            or int(r["year"]) not in CYCLES
            or r["location"] not in STATE_CODES | {"US"}
            or {r["cand1_party"], r["cand2_party"]} != {"DEM", "REP"}
        ):
            continue
        end, election = [
            datetime.strptime(r[k], "%m/%d/%Y").date() for k in ("polldate", "electiondate")
        ]
        if not 0 <= (election - end).days <= 21:
            continue
        sign = 1 if r["cand1_party"] == "DEM" else -1
        margin, actual = sign * float(r["margin_poll"]), sign * float(r["margin_actual"])
        if not all(math.isfinite(x) and abs(x) <= 100 for x in (margin, actual)):
            raise ValueError("Invalid historical margin")
        try:
            sample = float(r["samplesize"])
            sample = sample if math.isfinite(sample) and sample > 0 else None
        except ValueError:
            sample = None
        row = {
            "cycle": int(r["year"]),
            "state": r["location"],
            "pollster": r["pollster"],
            "rating_id": r["pollster_rating_id"],
            "end_date": end.isoformat(),
            "election_date": election.isoformat(),
            "margin": margin,
            "actual": actual,
            "sample_size": sample,
            "question_id": r["question_id"],
        }
        row["pollster"] = identity(row)
        rows.append(row)
    return rows, meta["sha256"]


def aggregate(rows, cutoff_date, effects, minimum):
    cutoff = date.fromisoformat(cutoff_date)
    groups = defaultdict(list)
    for r in rows:
        age = (cutoff - date.fromisoformat(r["end_date"])).days
        if 0 <= age <= 21 and r.get("sample_size") is not None:
            groups[r["pollster"]].append(r)
    if len(groups) < minimum:
        return None
    numerator = denominator = 0.0
    members = []
    for name, values in sorted(groups.items()):
        latest = max(r["end_date"] for r in values)
        selected = [r for r in values if r["end_date"] == latest]
        variants = sorted({(r["margin"], float(r["sample_size"])) for r in selected})
        margin = sum(v[0] for v in variants) / len(variants)
        sample = sum(v[1] for v in variants) / len(variants)
        weight = 2 ** (-(cutoff - date.fromisoformat(latest)).days / 7) * math.sqrt(
            min(sample, 2000)
        )
        correction = effects.get(name, {}).get("correction", 0)
        numerator += weight * (margin + correction)
        denominator += weight
        members.append(
            {
                "pollster": name,
                "end_date": latest,
                "margin": margin,
                "correction": correction,
                "effective_sample": sample,
                "weight": weight,
                "question_ids": sorted({r["question_id"] for r in selected}),
            }
        )
    return {"margin": numerator / denominator, "pollsters": len(groups), "members": members}


def fit(rows):
    actual_groups = defaultdict(set)
    for r in rows:
        actual_groups[(r["cycle"], r["state"])].add(r["actual"])
    actuals = {}
    for key, values in actual_groups.items():
        if max(values) - min(values) > 0.05:
            raise ValueError("Conflicting earlier-cycle actual margins")
        actuals[key] = sum(values) / len(values)
    residuals = []
    national_errors = {}
    for cycle in (2008, 2012, 2016, 2020):
        effects = house_effects(rows, cycle)
        groups = defaultdict(list)
        for r in rows:
            if r["cycle"] == cycle:
                groups[r["state"]].append(r)
        elections = {r["election_date"] for r in groups.get("US", [])}
        if len(elections) != 1:
            continue
        cutoff = (date.fromisoformat(next(iter(elections))) - timedelta(days=1)).isoformat()
        national = aggregate(groups["US"], cutoff, effects, 3)
        if national is None:
            continue
        en = actuals[(cycle, "US")] - national["margin"]
        national_errors[cycle] = en
        for state, polls in sorted(groups.items()):
            if state == "US":
                continue
            state_agg = aggregate(polls, cutoff, effects, 2)
            if state_agg is not None:
                residuals.append(
                    {
                        "cycle": cycle,
                        "state": state,
                        "state_error": actuals[(cycle, state)] - state_agg["margin"],
                        "national_error": en,
                        "house_training_cycles": sorted(
                            {r["cycle"] for r in rows if r["cycle"] < cycle}
                        ),
                    }
                )
    grouped = defaultdict(list)
    for r in residuals:
        grouped[r["cycle"]].append(r)
    if len(grouped) < 3 or len(residuals) < 20:
        raise ValueError("Insufficient state/national calibration")
    cycles = sorted(grouped)
    en = np.array([national_errors[c] for c in cycles])
    es = np.array([np.mean([r["state_error"] for r in grouped[c]]) for c in cycles])
    national_bias = float(en.mean())
    state_bias = float(es.mean())
    raw_var = float(en.var(ddof=1))
    slope = float(np.cov(en, es, ddof=1)[0, 1] / raw_var) if raw_var > 1e-12 else 1.0
    beta = float(np.clip((len(cycles) * slope + 4) / (len(cycles) + 4), 0, 2))
    by_state = defaultdict(list)
    for r in residuals:
        by_state[r["state"]].append(r["state_error"])
    biases = {s: (sum(by_state[s]) + 4 * state_bias) / (len(by_state[s]) + 4) for s in STATE_CODES}
    idio_var = float(
        np.mean(
            [
                np.mean(
                    [
                        (
                            r["state_error"]
                            - biases[r["state"]]
                            - beta * (r["national_error"] - national_bias)
                        )
                        ** 2
                        for r in grouped[c]
                    ]
                )
                for c in cycles
            ]
        )
    )
    idio_var *= len(residuals) / (len(residuals) - 1)
    leans, lean_variances, lean_changes = {}, {}, {}
    for state in sorted(STATE_CODES):
        if (2020, state) not in actuals or (2020, "US") not in actuals:
            raise ValueError("Missing 2020 state/national prior lean")
        leans[state] = actuals[(2020, state)] - actuals[(2020, "US")]
        changes = []
        for a, b in pairwise(CYCLES):
            if all(k in actuals for k in [(a, state), (a, "US"), (b, state), (b, "US")]):
                changes.append(
                    (actuals[(b, state)] - actuals[(b, "US")])
                    - (actuals[(a, state)] - actuals[(a, "US")])
                )
        lean_changes[state] = changes
        lean_variances[state] = (
            max(25, float(np.var(changes, ddof=1))) if len(changes) > 1 else 25.0
        )
    return {
        "cycles": cycles,
        "state_cycle_residuals": residuals,
        "national_errors": national_errors,
        "national_bias": national_bias,
        "state_bias_global": state_bias,
        "state_biases": biases,
        "beta": beta,
        "national_variance": max(4, raw_var),
        "idiosyncratic_variance": max(4, idio_var),
        "covariance_inflation": 1 + 1 / len(cycles),
        "prior_leans": leans,
        "prior_lean_variances": lean_variances,
        "prior_lean_changes": lean_changes,
    }


def posterior(mean, covariance, indices, observations, error_covariance):
    mean, covariance = np.asarray(mean, dtype=float), np.asarray(covariance, dtype=float)
    if not indices:
        return mean.copy(), covariance.copy()
    indices = np.asarray(indices, dtype=int)
    innovation = covariance[np.ix_(indices, indices)] + error_covariance
    gain = np.linalg.solve(innovation, covariance[indices, :]).T
    updated = mean + gain @ (np.asarray(observations) - mean[indices])
    updated_cov = covariance - gain @ covariance[indices, :]
    updated_cov = (updated_cov + updated_cov.T) / 2
    if np.linalg.eigvalsh(updated_cov).min() < -1e-8:
        raise ValueError("Non-PSD posterior covariance")
    return updated, updated_cov


def joint_positive(mean_a, mean_b, var_a, var_b, cov):
    a, b = mean_a / math.sqrt(var_a), mean_b / math.sqrt(var_b)
    rho = cov / math.sqrt(var_a * var_b)
    if abs(rho) >= 1:
        raise ValueError("Degenerate joint normal correlation")
    value = quad(
        lambda x: norm.pdf(x) * norm.cdf((b - rho * x) / math.sqrt(1 - rho * rho)),
        -np.inf,
        a,
        epsabs=1e-8,
    )[0]
    return float(np.clip(value, 0, min(norm.cdf(a), norm.cdf(b))))


def state_names():
    names = {}
    for p, _ in RawStore().iter_records("kalshi_joint_election_catalog_v1"):
        for m in json.loads(p)["markets"]:
            prefix = m["ticker"].split("-")[0]
            if not prefix.startswith("PRESPARTY") or prefix[-2:] not in STATE_CODES:
                continue
            match = re.search(
                r"party wins ([A-Za-z ,]+) in the 2024 presidential election", m["rules_primary"]
            )
            if not match:
                raise ValueError("Unknown state-name rule")
            code = prefix[-2:]
            label = (
                "District of Columbia"
                if code == "DC" and match[1] == "Washington, District of Columbia"
                else match[1]
            )
            if code in names and names[code] != label:
                raise ValueError("Conflicting state identity")
            names[code] = label
    if set(names) != STATE_CODES:
        raise ValueError("Incomplete canonical state roster")
    return names


def main():
    rows, history_hash = historical()
    cal = fit(rows)
    polls = json.loads(DATA.read_text())["polls"]
    names = state_names()
    reverse = {v: k for k, v in names.items()} | {"National": "US"}
    jurisdictions = ["US"] + sorted(STATE_CODES)
    prior_mean = np.array([0] + [cal["prior_leans"][s] for s in jurisdictions[1:]])
    prior_cov = np.full((len(jurisdictions), len(jurisdictions)), 625.0)
    for i, state in enumerate(jurisdictions[1:], 1):
        prior_cov[i, i] += cal["prior_lean_variances"][state]
    effects = house_effects(rows, 2024)
    forecasts = []
    day, last = date(2024, 10, 22), date(2024, 11, 4)
    while day <= last:
        cutoff = int(
            datetime.combine(day, datetime.min.time()).replace(hour=12, tzinfo=UTC).timestamp()
        )
        groups = defaultdict(list)
        for p in polls:
            if p["available"] <= cutoff and p["state"] in reverse:
                groups[reverse[p["state"]]].append(dict(p, pollster=identity(p)))
        aggregates = {
            s: aggregate(groups[s], day.isoformat(), effects, 3 if s == "US" else 2)
            for s in jurisdictions
        }
        if aggregates["US"] is None:
            day += timedelta(days=1)
            continue
        observed = [i for i, s in enumerate(jurisdictions) if aggregates[s] is not None]
        values = [
            aggregates[jurisdictions[i]]["margin"]
            + (cal["national_bias"] if i == 0 else cal["state_biases"][jurisdictions[i]])
            for i in observed
        ]
        common = np.array([1 if i == 0 else cal["beta"] for i in observed])
        error = cal["national_variance"] * np.outer(common, common)
        for j, i in enumerate(observed):
            if i != 0:
                error[j, j] += cal["idiosyncratic_variance"]
        error *= cal["covariance_inflation"]
        for model in ("correlated_poll_error", "diagonal_poll_error_control"):
            r = error if model == "correlated_poll_error" else np.diag(np.diag(error))
            mean, cov = posterior(prior_mean, prior_cov, observed, values, r)
            probabilities = {
                s: float(norm.cdf(mean[i] / math.sqrt(cov[i, i])))
                for i, s in enumerate(jurisdictions)
            }
            joints = {
                s: joint_positive(mean[0], mean[i], cov[0, 0], cov[i, i], cov[0, i])
                for i, s in enumerate(jurisdictions)
                if i
            }
            forecasts.append(
                {
                    "model": model,
                    "decision": cutoff,
                    "date": day.isoformat(),
                    "jurisdictions": jurisdictions,
                    "observed_jurisdictions": [jurisdictions[i] for i in observed],
                    "aggregates": {s: a for s, a in aggregates.items() if a is not None},
                    "source_question_ids": sorted(
                        p["question_id"]
                        for p in polls
                        if p["available"] <= cutoff and p["state"] in reverse
                    ),
                    "mean": mean.tolist(),
                    "covariance": cov.tolist(),
                    "p_dem": probabilities,
                    "p_dem_national_and_state": joints,
                }
            )
        day += timedelta(days=1)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.json").write_text(
        json.dumps(dict(cal, history_source_sha256=history_hash), indent=2) + "\n"
    )
    (OUT / "forecast_parameters.json").write_text(json.dumps(forecasts, indent=2) + "\n")
    print(
        json.dumps(
            {
                "historical_rows": len(rows),
                "calibration_cycles": cal["cycles"],
                "state_cycle_residuals": len(cal["state_cycle_residuals"]),
                "beta": cal["beta"],
                "forecasts": len(forecasts),
                "jurisdictions": len(jurisdictions),
            }
        )
    )


if __name__ == "__main__":
    main()
