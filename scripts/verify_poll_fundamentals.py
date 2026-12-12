"""Independent arithmetic, timing and source-membership checks for the blend."""

import hashlib
import json
import math
import statistics

from scipy.stats import t

from pp.data.store import RawStore
from scripts.extract_fair_fundamentals import ROOT
from scripts.kalshi_poll_fundamentals_model import OUT


def main():
    fundamentals = json.loads((ROOT / "fundamentals.json").read_text())
    raw = {m["sha256"]: (p, m) for p, m in RawStore().iter_records("fair_election_fundamentals_v1")}
    for capture in fundamentals["captures"]:
        _, meta = raw[capture["raw_sha256"]]
        if meta["kind"] != "archived_publisher_forecast":
            raise ValueError("Non-archived current page used")
        if any(r["capture"] != meta["capture"] for r in capture["rows"]):
            raise ValueError("Capture provenance mismatch")
    cal = json.loads((OUT / "calibration.json").read_text())
    if len(cal["pairs"]) < 4 or any(r["cycle"] >= 2024 for r in cal["pairs"]):
        raise ValueError("Calibration cycle leakage")
    for model, parameters in cal["models"].items():
        w = 0.25 if model == "quarter_fundamentals_blend" else 0
        errors = [
            r["actual_margin"] - (w * r["fundamental_margin"] + (1 - w) * r["poll_margin"])
            for r in cal["pairs"]
        ]
        assert math.isclose(parameters["bias"], statistics.mean(errors), abs_tol=1e-12)
        assert math.isclose(parameters["sigma"], max(2, statistics.stdev(errors)), abs_tol=1e-12)
        for row in cal["pairs"]:
            assert all(year < row["cycle"] for year in row["house_training_cycles"])
    forecasts = json.loads((OUT / "forecast_parameters.json").read_text())
    for row in forecasts:
        fundamental = row["fundamental"]
        candidates = [
            r
            for capture in fundamentals["captures"]
            for r in capture["rows"]
            if r["available"] <= row["decision"]
        ]
        selected = max(candidates, key=lambda r: (r["available"], r["prediction_date"]))
        assert all(fundamental[k] == value for k, value in selected.items())
        assert fundamental["available"] <= row["decision"]
        w = 0.25 if row["model"] == "quarter_fundamentals_blend" else 0
        expected = (
            w * (2 * fundamental["democratic_two_party_share"] - 100)
            + (1 - w) * row["poll"]["margin"]
        )
        parameters = cal["models"][row["model"]]
        mean = expected + parameters["bias"]
        scale = parameters["sigma"] * math.sqrt(1 + 1 / len(cal["pairs"]))
        assert math.isclose(row["mean"], mean, abs_tol=1e-12)
        assert math.isclose(row["scale"], scale, abs_tol=1e-12)
        assert math.isclose(
            row["p_dem"]["US"], float(t.cdf(mean / scale, df=len(cal["pairs"]) - 1)), abs_tol=1e-12
        )
    source = json.loads((OUT / "source_manifest.json").read_text())
    assert (
        source["fundamentals_sha256"]
        == hashlib.sha256((ROOT / "fundamentals.json").read_bytes()).hexdigest()
    )
    result = {
        "status": "passed",
        "forecasts": len(forecasts),
        "earlier_elections": len(cal["pairs"]),
        "scope": "Source membership and forecast arithmetic/timing; original poll revision receipts, fills and independent future profitability unproven",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
