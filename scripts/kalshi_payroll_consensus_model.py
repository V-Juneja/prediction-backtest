"""Empirical past-report error distributions; no fitted parametric tails."""

import hashlib
import json

from scripts.extract_cpi_vintages import shift
from scripts.extract_payroll_consensus import OUT, ROOT, SPEC


def probability(center, errors, threshold):
    if len(errors) < 30:
        raise ValueError("Thirty older report errors required")
    return (sum(center + error > threshold for error in errors) + 0.5) / (len(errors) + 1)


def build(current, historical, model):
    if current["calendar_available"] > current["decision"]:
        raise ValueError("Current consensus unavailable at decision")
    if model not in ("calendar_consensus_empirical", "previous_first_print_empirical_control"):
        raise ValueError("Unknown consensus model")
    training = sorted(
        [
            r
            for r in historical
            if shift(current["target"], -84) <= r["target"] < current["target"]
            and r["available"] < current["decision"]
        ],
        key=lambda r: r["target"],
    )[-60:]
    if len(training) < 30:
        return None
    is_consensus = model == "calendar_consensus_empirical"
    return {
        "target": current["target"],
        "decision": current["decision"],
        "model": model,
        "center": current["consensus_jobs"] if is_consensus else current["control_jobs"],
        "errors": [r["consensus_error"] if is_consensus else r["control_error"] for r in training],
        "training_targets": [r["target"] for r in training],
        "training_available": [r["available"] for r in training],
        "calendar_sha256": current["calendar_sha256"],
        "calendar_available": current["calendar_available"],
    }


def main():
    path = ROOT / "inputs.json"
    inputs = json.loads(path.read_text())
    models = json.loads(SPEC.read_text())["models"]
    forecasts = [
        row
        for current in inputs["current"]
        for model in models
        if (row := build(current, inputs["historical"], model)) is not None
    ]
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "forecasts": forecasts,
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(),
    }
    (OUT / "forecasts.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {"forecasts": len(forecasts), "training_counts": [len(r["errors"]) for r in forecasts]}
        )
    )


if __name__ == "__main__":
    main()
