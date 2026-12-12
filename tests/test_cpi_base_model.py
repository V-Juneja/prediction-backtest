from datetime import UTC, datetime

import pytest

from scripts.kalshi_cpi_base_model import bridge, calibrate, decision, raw_forecast


def test_exact_index_bridge_uses_compounding():
    assert bridge(105, 100, 0) == pytest.approx(5)
    assert bridge(105, 100, 0.2) > 5.2
    assert decision("2025-12") == int(datetime(2026, 1, 1, 12, tzinfo=UTC).timestamp())


def test_calibration_rejects_current_and_unavailable_future_labels():
    current = {"target": "2025-04", "decision": 100, "model": "M", "raw_yoy_mean": 3.0}
    rows = [
        {
            "target": "2025-01",
            "label_available": 10,
            "model": "M",
            "raw_yoy_mean": 2.0,
            "realized_yoy": 2.1,
        },
        {
            "target": "2025-02",
            "label_available": 20,
            "model": "M",
            "raw_yoy_mean": 2.0,
            "realized_yoy": 2.2,
        },
        {
            "target": "2025-03",
            "label_available": 101,
            "model": "M",
            "raw_yoy_mean": 2.0,
            "realized_yoy": 999,
        },
        dict(current, label_available=1, realized_yoy=999),
    ]
    spec = {
        "calibration_lookback": 24,
        "minimum_calibration_errors": 2,
        "minimum_annual_sigma": 0.1,
    }
    result = calibrate(current, rows, spec)
    assert result["mean"] == pytest.approx(3.15)
    assert result["calibration_targets"] == ["2025-01", "2025-02"]


def test_future_snapshot_does_not_supply_missing_current_inputs():
    cutoff = decision("2025-04")
    snapshots = [
        {"vintage": "2025-05-13", "available": cutoff + 1, "observations": {"2025-04": "999"}}
    ]
    assert (
        raw_forecast(
            "2025-04",
            snapshots,
            "last_yoy_index_control",
            {"training_window_months": 84, "minimum_training_rows": 60},
        )
        is None
    )


def test_usable_forecasts_ignore_a_future_release_snapshot():
    from scripts.extract_cpi_vintages import shift

    target = "2025-04"
    cutoff = decision(target)
    obs = {}
    month = "2015-01"
    i = 0
    while month < target:
        obs[month] = str(200 * 1.002**i)
        month = shift(month, 1)
        i += 1
    old = {"vintage": "2025-04-10", "available": cutoff - 86400, "observations": obs}
    future = {
        "vintage": "2025-05-13",
        "available": cutoff + 86400,
        "observations": dict(obs, **{target: "999"}),
    }
    spec = {"training_window_months": 84, "minimum_training_rows": 60}
    for model in (
        "seasonal_momentum_index_bridge",
        "seasonal_index_bridge_control",
        "last_yoy_index_control",
    ):
        prior = raw_forecast(target, [old], model, spec)
        assert prior is not None
        assert raw_forecast(target, [old, future], model, spec) == prior
