"""Independent as-of membership checks for PPI vectors, training and calibration."""

import hashlib
import json
import math

from scripts.extract_cpi_vintages import shift
from scripts.extract_ppi_headlines import DATA
from scripts.kalshi_ppi_model import OUT, SPEC


def main():
    data = json.loads(DATA.read_text())
    spec = json.loads(SPEC.read_text())
    vectors = json.loads((OUT / "asof_vectors.json").read_text())
    records = json.loads((OUT / "forecast_parameters.json").read_text())
    releases = {r["target"]: r for r in data["first_releases"]["PPIFIS"]}
    for row in vectors:
        values = []
        chosen = {}
        for series in ("PPIFIS", "PPIDES", "WPSID61"):
            eligible = [s for s in data["snapshots"][series] if s["available"] <= row["decision"]]
            latest = max(eligible, key=lambda s: s["available"])
            assert latest["vintage"] == row["source_vintages"][series]
            assert latest["available"] == row["source_available"][series]
            assert latest["observations"].get(row["target"]) is None
            chosen[series] = latest
        for series, lag in [
            ("PPIFIS", 1),
            ("PPIFIS", 2),
            ("PPIFIS", 3),
            ("PPIDES", 1),
            ("WPSID61", 1),
        ]:
            obs = chosen[series]["observations"]
            a, b = (float(obs[shift(row["target"], -k)]) for k in (lag, lag + 1))
            values.append(100 * (a / b - 1))
        assert all(
            math.isclose(a, b, abs_tol=1e-10) for a, b in zip(values, row["features"], strict=True)
        )
        release = releases[row["target"]]
        assert row["release_date"] == release["vintage"]
        assert row["label_available"] == release["available"] > row["decision"]
        assert row["label"] == float(release["change"]["headline"])
    lookup = {r["target"]: r for r in vectors}
    for row in records:
        expected = sorted(
            r["target"]
            for r in vectors
            if shift(row["target"], -spec["training_window_months"]) <= r["target"] < row["target"]
            and r["label"] is not None
            and r["label_available"] < row["decision"]
        )[-spec["minimum_training_rows"] :]
        assert len(expected) == spec["minimum_training_rows"]
        assert row["training_targets"] == expected
        for target in expected:
            assert lookup[target]["decision"] < row["decision"]
        cal = row["calibrated"]
        if cal is not None:
            expected = sorted(
                r["target"]
                for r in records
                if r["model"] == row["model"]
                and r["target"] < row["target"]
                and r["label_available"] < row["decision"]
                and r["label"] is not None
            )[-spec["calibration_lookback"] :]
            assert len(expected) >= spec["minimum_calibration_errors"]
            assert cal["calibration_targets"] == expected
    result = {
        "status": "passed",
        "vectors_checked": len(vectors),
        "raw_forecasts_checked": len(records),
        "calibrated_forecasts_checked": sum(r["calibrated"] is not None for r in records),
        "vintage_data_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "scope": "As-of feature/label membership, older training/calibration; not source receipt authentication or executable fills",
    }
    (OUT / "forecast_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
