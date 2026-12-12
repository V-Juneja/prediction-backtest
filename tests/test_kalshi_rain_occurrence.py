from copy import deepcopy
from datetime import UTC, datetime, timedelta

import pytest

from scripts.kalshi_rain_occurrence import calibrated_probabilities, raw_probability


def sample_forecast():
    target = datetime(2026, 8, 1, tzinfo=UTC)
    runtime = target - timedelta(hours=12)
    day = {"target": target.date().isoformat(), "runtime": int(runtime.timestamp())}
    rows = [
        {
            "station": "KNYC",
            "model": "GFS",
            "runtime_utc": runtime.isoformat(),
            "ftime_utc": (target + timedelta(hours=h)).isoformat(),
            "p06": 20,
        }
        for h in (6, 12, 18, 24, 30)
    ]
    return day, rows


def test_all_exact_forecast_windows_required_and_percent_not_qpf():
    day, rows = sample_forecast()
    assert raw_probability(day, rows) == pytest.approx(1 - 0.8**5)
    assert raw_probability(day, rows[:-1]) is None
    for row in rows:
        row["q06"] = 5  # category is not used as inches or probability
    assert raw_probability(day, rows) == pytest.approx(1 - 0.8**5)


@pytest.mark.parametrize(
    "field,value",
    [("station", "KJFK"), ("model", "NAM"), ("runtime_utc", "2026-08-01T00:00:00+00:00")],
)
def test_wrong_station_model_or_future_run_is_not_borrowed(field, value):
    day, rows = sample_forecast()
    for row in rows:
        row[field] = value
    assert raw_probability(day, rows) is None


def test_invalid_probability_does_not_become_an_edge():
    day, rows = sample_forecast()
    rows[0]["p06"] = float("nan")
    with pytest.raises(ValueError):
        raw_probability(day, rows)


def test_training_is_resolved_prior_only_and_current_label_not_a_feature():
    history = [
        {
            "target": f"2026-07-{i:02}",
            "resolved": i,
            "decision": i,
            "raw_p": 0.1 if i % 2 else 0.8,
            "y": i % 2,
        }
        for i in range(1, 31)
    ]
    day = {"target": "2026-08-01", "decision": 100, "raw_p": 0.6, "y": 0, "resolved": 200}
    future = {"target": "2026-07-31", "decision": 31, "resolved": 101, "raw_p": 0.6, "y": 0}
    spec = {"minimum_training_days": 30, "minimum_training_examples_each_class": 5}
    expected = calibrated_probabilities(day, history, spec)
    other = deepcopy(day)
    other["y"] = 1
    future["y"] = 1
    assert calibrated_probabilities(other, [*history, other, future], spec) == expected
