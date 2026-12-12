import pytest

from scripts.kalshi_retail_model import calibrate, forecast


def rows():
    return [
        {
            "target": f"{2020 + i // 12}-{i % 12 + 1:02d}",
            "available": i,
            "decision": i - 1,
            "features": [float(i)] * 8,
            "headline": 2.0,
        }
        for i in range(40)
    ]


def test_training_excludes_future_labels_and_current_target():
    history = rows()
    current = {"target": "2024-01", "decision": 35, "features": [4.0] * 8}
    result = forecast(current, history, "card_auto_fuel_ridge")
    assert len(result["training_targets"]) == 35
    assert result["raw_mean"] == pytest.approx(2)
    assert forecast({**current, "decision": 29}, history, "retail_ar_control") is None
    changed = [dict(r, headline=1000000) if r["available"] >= 35 else r for r in history]
    assert forecast(current, changed, "card_auto_fuel_ridge")["raw_mean"] == result["raw_mean"]


def test_calibration_requires_older_prequential_errors_and_floors_scale():
    current = {"target": "2024-01", "decision": 100, "model": "last_print_control", "raw_mean": 1}
    history = [dict(r, model="last_print_control", raw_mean=1) for r in rows()[:12]]
    assert calibrate(current, history[:11]) is None
    result = calibrate(current, history)
    assert result["mean"] == 2
    assert result["sigma"] == 0.2
    assert result["df"] == 11
    history[-1]["available"] = 101
    assert calibrate(current, history) is None
