"""Verify published-vintage membership and causal calibration on saved rows."""

import hashlib
import json

from scripts.collect_cpi_vintages import OUT
from scripts.extract_cpi_vintages import DATA


def main():
    data = json.loads(DATA.read_text())
    snapshots = {s["vintage"]: s for s in data["snapshots"]}
    rows = json.loads((OUT / "forecast_parameters.json").read_text())
    lookup = {(r["model"], r["target"]): r for r in rows}
    checked = calibrated = 0
    for row in rows:
        eligible = [s for s in snapshots.values() if s["available"] <= row["decision"]]
        source = max(eligible, key=lambda s: s["available"])
        if (
            source["vintage"] != row["snapshot_vintage"]
            or source["available"] != row["snapshot_available"]
        ):
            raise ValueError("Wrong as-of snapshot")
        if len(row["training_targets"]) != 60 or any(
            m >= row["target"] or source["observations"].get(m) is None
            for m in row["training_targets"]
        ):
            raise ValueError("Invalid historical training membership")
        if source["observations"].get(row["target"]) is not None:
            raise ValueError("Forecast made after the target index was public")
        if row["calibrated"] is not None:
            for target in row["calibrated"]["calibration_targets"]:
                older = lookup[row["model"], target]
                if target >= row["target"] or older["label_available"] >= row["decision"]:
                    raise ValueError("Unavailable prequential calibration outcome")
            calibrated += 1
        checked += 1
    result = {
        "status": "passed",
        "raw_forecasts_checked": checked,
        "calibrated_forecasts_checked": calibrated,
        "vintage_data_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "scope": "As-of membership and earlier-outcome calibration, not source receipt authentication or tradable profit",
    }
    (OUT / "forecast_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
