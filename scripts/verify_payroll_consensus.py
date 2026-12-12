"""Reconcile the empirical forecasts to matched historical report errors."""

import hashlib
import json
import math
from collections import defaultdict

from pp.data.store import RawStore
from scripts.extract_payroll_consensus import OUT, ROOT, SOURCE_DATA


def main():
    path = ROOT / "inputs.json"
    inputs = json.loads(path.read_text())
    assert inputs["source_release_sha256"] == hashlib.sha256(SOURCE_DATA.read_bytes()).hexdigest()
    raw = defaultdict(list)
    for _, meta in RawStore().iter_records("payroll_consensus_discovery_v1"):
        raw[meta["sha256"]].append(meta)
    prints = {
        m["sha256"]: m
        for _, m in RawStore().iter_records("alfred_payroll_revision_v1")
        if m.get("kind") == "graph_csv"
    }
    history = {r["target"]: r for r in inputs["historical"]}
    for row in history.values():
        assert any(m["kind"] == "historical_calendar_csv" for m in raw[row["calendar_sha256"]])
        assert prints[row["first_print_sha256"]]["vintage"] == row["release_date"]
        assert row["consensus_error"] == row["first_print_jobs"] - row["consensus_jobs"]
        assert row["control_error"] == row["first_print_jobs"] - row["control_jobs"]
    current = {r["target"]: r for r in inputs["current"]}
    for row in current.values():
        assert row["calendar_available"] <= row["decision"]
        assert any(
            m.get("sha") == row["commit_sha"]
            and m.get("release_date") == row["release_date"]
            and m.get("kind") == "immutable_calendar"
            for m in raw[row["calendar_sha256"]]
        )
    forecasts = json.loads((OUT / "forecasts.json").read_text())
    assert forecasts["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    parameters = {}
    for row in forecasts["forecasts"]:
        source = current[row["target"]]
        assert row["decision"] == source["decision"]
        consensus = row["model"] == "calendar_consensus_empirical"
        assert row["center"] == source["consensus_jobs" if consensus else "control_jobs"]
        older = [history[target] for target in row["training_targets"]]
        assert 30 <= len(older) <= 60
        assert all(r["available"] < row["decision"] and r["target"] < row["target"] for r in older)
        assert row["errors"] == [
            r["consensus_error" if consensus else "control_error"] for r in older
        ]
        parameters[(row["target"], row["model"])] = row
    audit = json.loads((OUT / "input_audit.json").read_text())
    contracts = {c["ticker"]: c for event in audit["events"] for c in event["contracts"]}
    predictions = json.loads((OUT / "predictions.json").read_text())
    for row in predictions:
        forecast = parameters[(row["target"], row["model"])]
        threshold = float(contracts[row["ticker"]]["threshold_jobs"])
        values = [forecast["center"] + e for e in forecast["errors"]]
        expected = (len([v for v in values if v > threshold]) + 0.5) / (len(values) + 1)
        assert math.isclose(expected, row["p"], abs_tol=1e-12)
    result = {
        "status": "passed",
        "historical_pairs": len(history),
        "current_forecasts": len(current),
        "model_forecasts": len(parameters),
        "quote_predictions": len(predictions),
        "scope": "Source membership, availability, error arithmetic and empirical tail counts; historical calendar version proxies remain unverified",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
