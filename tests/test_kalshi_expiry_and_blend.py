from copy import deepcopy

import pytest

from scripts.kalshi_expiry_calibration import estimate
from scripts.kalshi_forecast_blend import combine


def test_expiry_calibration_ignores_unsettled_and_current_event_labels():
    spec = {"probability_bins": 5, "minimum_cell_events": 1, "shrinkage_event_count": 1}
    row = {"p": 0.3, "series": "A", "event": "current", "horizon": 6, "decision": 100}
    past = {
        "p": 0.3,
        "y": 1,
        "series": "A",
        "event": "past",
        "horizon": 6,
        "decision": 10,
        "resolved": 20,
    }
    future = {
        "p": 0.3,
        "y": 0,
        "series": "A",
        "event": "future",
        "horizon": 6,
        "decision": 10,
        "resolved": 101,
    }
    sibling = {
        "p": 0.3,
        "y": 0,
        "series": "A",
        "event": "current",
        "horizon": 6,
        "decision": 10,
        "resolved": 20,
    }
    expected = estimate(row, [past], "expiry_price_cell", spec)
    assert expected == pytest.approx((0.65, 1))
    assert estimate(row, [past, future, sibling], "expiry_price_cell", spec) == expected
    future["y"] = 1
    sibling["y"] = 1
    assert estimate(row, [past, future, sibling], "expiry_price_cell", spec) == expected


def test_expiry_training_collapses_event_and_separates_horizon():
    spec = {"probability_bins": 5, "minimum_cell_events": 2, "shrinkage_event_count": 1}
    row = {"p": 0.3, "series": "A", "event": "now", "horizon": 6, "decision": 100}
    old = {
        "p": 0.3,
        "y": 1,
        "series": "A",
        "event": "past",
        "horizon": 6,
        "decision": 10,
        "resolved": 20,
    }
    assert estimate(row, [old, old], "expiry_price_cell", spec) is None
    other = dict(old, event="other", horizon=24)
    assert estimate(row, [old, other], "expiry_price_cell", spec) is None
    assert estimate(row, [old, other], "price_cell_control", spec) is not None


def blend_fixture():
    spec = {
        "kinds": ["low"],
        "components": ["intraday_ridge", "observed_gap"],
        "weights": [0.5, 0.5],
        "observation_lag_minutes": 30,
    }
    base = {
        "event": "E",
        "ticker": "T",
        "decision": 3000,
        "entry": 6600,
        "latest_observation": 1200,
        "bid": 0.3,
        "ask": 0.32,
        "outcome": 1,
    }
    predictions = [
        dict(base, model="low:intraday_ridge:lag30m", p=0.2),
        dict(base, model="low:observed_gap:lag30m", p=0.6),
    ]
    return spec, predictions


def test_blend_uses_common_rows_and_fixed_weights():
    spec, predictions = blend_fixture()
    rows, missing = combine(predictions, spec)
    assert missing == 0
    assert rows[0]["probabilities"]["equal_blend"] == pytest.approx(0.4)
    assert combine(predictions[:1], spec) == ([], 1)
    predictions[0]["outcome"] = 0
    predictions[1]["outcome"] = 0
    assert combine(predictions, spec)[0][0]["probabilities"] == rows[0]["probabilities"]


@pytest.mark.parametrize("failure", ["quote", "duplicate", "future_observation", "nan", "weights"])
def test_blend_rejects_inconsistent_inputs(failure):
    spec, predictions = blend_fixture()
    predictions = deepcopy(predictions)
    if failure == "quote":
        predictions[1]["ask"] = 0.33
    if failure == "duplicate":
        predictions.append(predictions[0])
    if failure == "future_observation":
        predictions[1]["latest_observation"] = 1201
    if failure == "nan":
        predictions[1]["p"] = float("nan")
    if failure == "weights":
        spec["weights"] = [0.8, 0.8]
    with pytest.raises(ValueError):
        combine(predictions, spec)
