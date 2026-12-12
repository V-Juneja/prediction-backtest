import pytest

from scripts.kalshi_payroll_revision_model import calibrate, forecast


def history():
    return [
        {
            "target": f"{2020 + i // 12}-{i % 12 + 1:02d}",
            "available": i,
            "features": [float(i)] * 7,
            "label": 12.0,
        }
        for i in range(40)
    ]


def test_revision_training_controls_and_future_labels():
    rows = history()
    current = {"target": "2024-01", "decision": 35, "features": [4.0] * 7}
    assert forecast(current, rows, "revision_ridge")["raw_mean"] == pytest.approx(12)
    assert forecast(current, rows, "rolling_revision_mean_control")["raw_mean"] == 12
    assert forecast(current, rows, "zero_revision_control")["raw_mean"] == 0
    changed = [dict(r, label=999999) if r["available"] >= 35 else r for r in rows]
    assert forecast(current, changed, "revision_ridge")["raw_mean"] == pytest.approx(12)
    assert forecast({**current, "decision": 29}, rows, "revision_ridge") is None


def test_revision_calibration_floor_and_availability_gate():
    rows = [dict(r, model="revision_ridge", raw_mean=10) for r in history()[:12]]
    current = {"model": "revision_ridge", "raw_mean": 20, "target": "2024-01", "decision": 100}
    result = calibrate(current, rows)
    assert result["mean"] == 22
    assert result["sigma"] == 25
    assert result["df"] == 11
    rows[-1]["available"] = 100
    assert calibrate(current, rows) is None
