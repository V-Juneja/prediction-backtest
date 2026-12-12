"""Cycle-weighted incumbency residual correction, with older-cycle CV uncertainty."""

import json
import math
import re
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from scipy.stats import t

from pp.data.store import RawStore
from scripts.extract_electoral_vote_polls import DATA
from scripts.kalshi_poll_model import (
    ALIASES,
    CYCLES,
    STATES,
    aggregate,
    asof_polls,
    historical,
    house_effects,
)

OUT = Path("reports/kalshi/incumbency_poll_v1")
SPEC = Path("experiments/specs/incumbency_poll_v1.json")


def flags():
    bridge_path = Path("data/derived/poll_fundamentals_v1/fair2022_text.json")
    bridge = json.loads(bridge_path.read_text())
    hashes = [
        m["sha256"]
        for _, m in RawStore().iter_records("fair_election_fundamentals_v1")
        if m.get("dataset") == "model2022"
    ]
    if hashes != [bridge["pdf_sha256"]]:
        raise ValueError("Historical incumbency PDF bridge mismatch")
    values = {}
    for line in bridge["text"].splitlines():
        match = re.fullmatch(
            r"(20\d{2})\s+\d+\.\d+\s+\d+\.\d+\s+(-?1)\s+(-?1|0)\s+[-\d.]+\s+[01]\s+[-\d.]+\s+[\d.]+\s+\d+",
            line,
        )
        if match and int(match[1]) in CYCLES:
            values[int(match[1])] = int(match[3])
    if set(values) != set(CYCLES):
        raise ValueError("Incomplete earlier candidate-incumbency flags")
    captures = json.loads(Path("data/derived/poll_fundamentals_v1/fundamentals.json").read_text())[
        "captures"
    ]
    earliest = min(captures, key=lambda c: min(r["available"] for r in c["rows"]))
    payloads = {m["sha256"]: p for p, m in RawStore().iter_records("fair_election_fundamentals_v1")}
    text = re.sub(r"<[^>]+>", " ", payloads[earliest["raw_sha256"]].decode())
    if "Biden Not Running" not in text or "no incumbency advantage" not in " ".join(text.split()):
        raise ValueError("Current candidate-incumbency source missing")
    return (
        values,
        {
            "value": 0,
            "available": min(r["available"] for r in earliest["rows"]),
            "raw_sha256": earliest["raw_sha256"],
        },
        hashes[0],
    )


def coefficients(residuals, incumbency, enabled):
    grouped = defaultdict(list)
    for r in residuals:
        grouped[r["cycle"]].append(r["error"])
    cycles = sorted(grouped)
    x = np.array([incumbency[c] for c in cycles], dtype=float)
    y = np.array([np.mean(grouped[c]) for c in cycles])
    coefficient = (
        float(((x - x.mean()) @ (y - y.mean())) / (((x - x.mean()) @ (x - x.mean())) + 4))
        if enabled
        else 0.0
    )
    return {"intercept": float(y.mean() - coefficient * x.mean()), "coefficient": coefficient}


def fit(residuals, incumbency, enabled):
    cycles = sorted({r["cycle"] for r in residuals})
    if len(cycles) < 4 or len(residuals) < 30:
        raise ValueError("Insufficient earlier election clusters")
    folds = []
    for held in cycles:
        training = [r for r in residuals if r["cycle"] != held]
        parameters = coefficients(training, incumbency, enabled)
        errors = [
            r["error"] - parameters["intercept"] - parameters["coefficient"] * incumbency[held]
            for r in residuals
            if r["cycle"] == held
        ]
        folds.append(
            {
                "held_cycle": held,
                "training_cycles": [c for c in cycles if c != held],
                **parameters,
                "errors": errors,
                "mean": float(np.mean(errors)),
                "state_variance": float(np.var(errors, ddof=1)) if len(errors) > 1 else 0,
            }
        )
    sigma = max(
        3,
        math.sqrt(
            float(np.mean([f["state_variance"] for f in folds]))
            + float(np.mean([f["mean"] ** 2 for f in folds]))
        ),
    )
    return {
        **coefficients(residuals, incumbency, enabled),
        "sigma": sigma,
        "scale": sigma * math.sqrt(1 + 1 / len(cycles)),
        "df": len(cycles) - 1,
        "folds": folds,
    }


def main():
    incumbency, current, flag_hash = flags()
    rows, history_hash = historical()
    residuals = []
    for cycle in CYCLES:
        groups = defaultdict(list)
        for row in rows:
            if row["cycle"] == cycle:
                groups[row["state"]].append(row)
        for state, polls in groups.items():
            dates, actuals = {r["election_date"] for r in polls}, {r["actual"] for r in polls}
            if len(dates) != 1 or max(actuals) - min(actuals) > 0.05:
                raise ValueError("Historical state outcome conflict")
            cutoff = (date.fromisoformat(next(iter(dates))) - timedelta(days=1)).isoformat()
            agg = aggregate(polls, cutoff, house_effects(rows, cycle))
            if agg:
                residuals.append(
                    {
                        "cycle": cycle,
                        "state": state,
                        "error": sum(actuals) / len(actuals) - agg["margin"],
                        "aggregate": agg,
                    }
                )
    models = json.loads(SPEC.read_text())["controls"]
    calibration = {model: fit(residuals, incumbency, model == models[0]) for model in models}
    polls = json.loads(DATA.read_text())["polls"]
    aliases = json.loads(ALIASES.read_text())["aliases"]
    effects = house_effects(rows, 2024)
    forecasts = []
    for offset in range(14):
        day = date(2024, 10, 22) + timedelta(days=offset)
        cutoff = int(
            datetime.combine(day, datetime.min.time()).replace(hour=12, tzinfo=UTC).timestamp()
        )
        if current["available"] > cutoff:
            raise ValueError("Current candidate flag not yet available")
        for state, label in STATES.items():
            available = asof_polls(polls, label, cutoff, aliases)
            agg = aggregate(available, day.isoformat(), effects)
            if not agg:
                continue
            for model, parameters in calibration.items():
                mean = (
                    agg["margin"]
                    + parameters["intercept"]
                    + parameters["coefficient"] * current["value"]
                )
                forecasts.append(
                    {
                        "state": state,
                        "date": day.isoformat(),
                        "decision": cutoff,
                        "model": model,
                        "aggregate": agg,
                        "mean": mean,
                        "p_dem": float(t.cdf(mean / parameters["scale"], df=parameters["df"])),
                        "source_poll_keys": [
                            {k: p[k] for k in ("report_date", "available", "raw_sha256")}
                            for p in available
                        ],
                    }
                )
    OUT.mkdir(parents=True, exist_ok=True)
    for name, value in [
        (
            "calibration",
            {
                "models": calibration,
                "residuals": residuals,
                "flags": incumbency,
                "current_flag": current,
                "history_raw_sha256": history_hash,
                "flag_pdf_sha256": flag_hash,
            },
        ),
        ("forecast_parameters", forecasts),
    ]:
        (OUT / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
    print(
        json.dumps(
            {
                "earlier_state_cycles": len(residuals),
                "election_cycles": sorted(incumbency),
                "forecasts": len(forecasts),
            }
        )
    )


if __name__ == "__main__":
    main()
