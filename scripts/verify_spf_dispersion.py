"""Independent level-growth/quantile arithmetic and constrained variance solve."""

import hashlib
import io
import json
import math
from collections import defaultdict

import numpy as np
from openpyxl import load_workbook

from pp.data.store import RawStore
from scripts.extract_spf_dispersion import GDP, OUT, ROOT


def quantile(values, p):
    ordered = sorted(values)
    position = len(ordered) * p
    if position == int(position):
        return (ordered[int(position) - 1] + ordered[int(position)]) / 2
    return ordered[math.ceil(position) - 1]


def constrained_variance(z, y):
    x = np.column_stack([np.ones(len(z)), z])
    candidates = [
        np.array([float(np.mean(y)), 0]),
        np.array([0, float(z @ y / (z @ z))]) if z @ z > 0 else np.zeros(2),
        np.zeros(2),
    ]
    ordinary = np.linalg.lstsq(x, y, rcond=None)[0]
    if np.all(ordinary >= 0):
        candidates.append(ordinary)
    return min(candidates, key=lambda b: np.sum((x @ b - y) ** 2))


def main():
    path = ROOT / "inputs.json"
    inputs = json.loads(path.read_text())
    raw = {m["dataset"]: (p, m) for p, m in RawStore().iter_records("spf_dispersion_v1")}
    assert inputs["raw_sha256"] == {k: m["sha256"] for k, (_, m) in raw.items()}
    assert inputs["gdp_archive_sha256"] == hashlib.sha256(GDP.read_bytes()).hexdigest()
    sheet = load_workbook(io.BytesIO(raw["individual"][0]), read_only=True, data_only=True)["RGDP"]
    original = {}
    counts = defaultdict(int)
    for y, q, identity, _, a, b, *_ in list(sheet.iter_rows(values_only=True))[1:]:
        if y >= 1992 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0
            for v in (a, b)
        ):
            original[(f"{int(y)}Q{int(q)}", int(identity))] = (a, b)
            counts[f"{int(y)}Q{int(q)}"] += 1
    for target, survey in inputs["surveys"].items():
        values = []
        for person in survey["participants"]:
            a, b = original[(target, person["id"])]
            assert a == person["previous_level"] and b == person["forecast_level"]
            value = 100 * math.expm1(4 * (math.log(b) - math.log(a)))
            assert math.isclose(value, person["growth"], abs_tol=1e-8)
            values.append(value)
        assert len(values) == counts[target]
        assert math.isclose(np.mean(values), survey["mean"], abs_tol=1e-8)
        assert math.isclose(
            quantile(values, 0.75) - quantile(values, 0.25), survey["iqr"], abs_tol=1e-8
        )
    rows = {r["target"]: r for r in inputs["rows"]}
    forecasts = json.loads((OUT / "forecasts.json").read_text())
    assert forecasts["input_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    for row in forecasts["forecasts"]:
        eligible = sorted(
            [
                r
                for r in rows.values()
                if r["target"] < row["target"] and r["release_available"] < row["decision"]
            ],
            key=lambda r: r["target"],
        )[-40:]
        assert [r["target"] for r in eligible] == row["training_targets"] and len(eligible) >= 30
        assert row["survey_available"] <= row["decision"]
        errors = np.array([r["actual"] - r["mean"] for r in eligible])
        bias = float(errors.mean())
        assert math.isclose(row["forecast_mean"], row["mean"] + bias, abs_tol=1e-10)
        if row["model"] == "spf_dispersion_variance":
            z = np.array([r["iqr"] ** 2 for r in eligible])
            y = (errors - bias) ** 2
            beta = constrained_variance(z, y)
        else:
            beta = np.array([errors.var(ddof=1), 0])
        assert np.allclose(
            beta, [row["variance_intercept"], row["dispersion_beta"]], rtol=1e-8, atol=1e-8
        )
        sigma = max(0.5, math.sqrt(float(beta[0] + beta[1] * row["iqr"] ** 2)))
        assert math.isclose(row["scale"], sigma * math.sqrt(1 + 1 / len(eligible)), rel_tol=1e-8)
        assert row["df"] == len(eligible) - 3
    result = {
        "status": "passed",
        "surveys": len(inputs["surveys"]),
        "labeled_rows": len(rows),
        "forecasts": len(forecasts["forecasts"]),
        "scope": "Raw participant membership, independent growth/quantiles and NNLS active-boundary solution; original receipts and probability calibration unproven",
    }
    (OUT / "verification.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
