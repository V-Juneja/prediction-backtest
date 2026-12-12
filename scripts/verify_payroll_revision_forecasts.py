"""Reconcile raw levels, revision arithmetic, predictors and fitted forecasts."""

import csv
import hashlib
import io
import json
import math
from decimal import Decimal

import numpy as np

from pp.data.store import RawStore
from scripts.collect_payroll_revision_vintages import OUT, SOURCE
from scripts.extract_cpi_vintages import shift
from scripts.extract_payroll_revisions import DATA
from scripts.payroll_revision_features import FEATURES


def main():
    source = json.loads(DATA.read_text())
    raw = {
        m["vintage"]: (p, m)
        for p, m in RawStore().iter_records(SOURCE)
        if m.get("kind") == "graph_csv"
    }
    snapshots = {r["vintage"]: r for r in source["snapshots"]}
    for vintage, snapshot in snapshots.items():
        payload, meta = raw[vintage]
        assert snapshot["raw_sha256"] == meta["sha256"]
        reader = csv.reader(io.StringIO(payload.decode("utf-8-sig")))
        assert next(reader) == ["observation_date", "PAYEMS_" + vintage.replace("-", "")]
        observations = {day[:7]: value if value not in ("", ".") else None for day, value in reader}
        assert observations == snapshot["observations"]
    labels = {r["target"]: r for r in source["releases"]}
    for row in labels.values():
        if row["revision_thousands"] is None:
            continue
        a = snapshots[row["release_date"]]["observations"]
        b = snapshots[row["previous_release_date"]]["observations"]
        months = [shift(row["target"], -lag) for lag in (1, 2, 3)]
        changes = [
            sum(Decimal(s[months[i]]) - Decimal(s[months[i + 1]]) for i in (0, 1)) for s in (a, b)
        ]
        assert changes[0] - changes[1] == Decimal(row["revision_thousands"])
    features = json.loads(FEATURES.read_text())
    rows = {r["target"]: r for r in features["rows"]}
    for row in rows.values():
        snapshot = snapshots[row["snapshot_vintage"]]
        assert snapshot["available"] < row["decision"]
        assert snapshot["observations"].get(row["target"]) is None
        levels = [
            Decimal(snapshot["observations"][shift(row["target"], -lag)]) for lag in (1, 2, 3, 4)
        ]
        expected = [float(levels[i] - levels[i + 1]) for i in range(3)]
        for lag in (1, 2, 3):
            prior = labels[shift(row["target"], -lag)]
            assert prior["available"] < row["decision"]
            expected.append(float(prior["revision_thousands"]))
        expected.append(int(row["target"].endswith("-01")))
        assert row["features"] == expected
    forecasts = json.loads((OUT / "forecasts.json").read_text())
    lookup = {(r["target"], r["model"]): r for r in forecasts["raw_forecasts"]}
    for row in lookup.values():
        train = [rows[target] for target in row["training_targets"]]
        assert 30 <= len(train) <= 60
        assert all(r["target"] < row["target"] and r["available"] < row["decision"] for r in train)
        y = np.array([r["label"] for r in train])
        if row["model"] == "zero_revision_control":
            expected = 0
        elif row["model"] == "rolling_revision_mean_control":
            expected = float(y.mean())
        else:
            x = np.array([r["features"] for r in train], dtype=float)
            center, scale = x.mean(axis=0), x.std(axis=0)
            scale[scale == 0] = 1
            z = (x - center) / scale
            beta = np.linalg.solve(z.T @ z + 10 * np.eye(x.shape[1]), z.T @ (y - y.mean()))
            expected = float(y.mean() + ((np.array(row["features"]) - center) / scale) @ beta)
        assert math.isclose(row["raw_mean"], expected, abs_tol=1e-8)
    for row in forecasts["forecasts"]:
        older = [lookup[(target, row["model"])] for target in row["calibration_targets"]]
        assert 12 <= len(older) <= 24
        assert all(r["target"] < row["target"] and r["available"] < row["decision"] for r in older)
        errors = np.array([r["label"] - r["raw_mean"] for r in older])
        assert math.isclose(row["mean"], row["raw_mean"] + float(errors.mean()), abs_tol=1e-9)
        assert math.isclose(
            row["scale"],
            max(25, float(errors.std(ddof=1))) * math.sqrt(1 + 1 / len(older)),
            abs_tol=1e-9,
        )
        assert row["df"] == len(older) - 1
    assert forecasts["feature_sha256"] == hashlib.sha256(FEATURES.read_bytes()).hexdigest()
    result = {
        "status": "passed",
        "snapshots": len(snapshots),
        "vectors": len(rows),
        "raw_forecasts": len(lookup),
        "calibrated_forecasts": len(forecasts["forecasts"]),
        "scope": "Raw-level arithmetic and timing plus independent ridge linear solve; original receipt times and executable depth unverified",
    }
    (OUT / "forecast_verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
