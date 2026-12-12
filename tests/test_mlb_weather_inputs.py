from datetime import timedelta

import pytest

from scripts.extract_mlb_weather_inputs import required_runtime, utc, weather_vector


@pytest.mark.parametrize("start", ["2026-08-11T00:05:00Z", "2026-08-11T19:20:00Z", "2026-08-11T18:00:00Z"])
def test_forecast_runtime_respects_both_cutoff_and_issuance_delay(start):
    start = utc(start)
    runtime = required_runtime(start)
    decision = start - timedelta(hours=6)
    assert runtime + timedelta(hours=6) <= decision
    assert runtime + timedelta(hours=18) > decision
    assert runtime.hour in (0, 12)


def test_missing_mos_codes_cannot_be_numeric_predictors():
    row = {"tmp": "70", "dpt": "50", "wsp": "10", "wdr": "90"}
    assert weather_vector(row) == pytest.approx([0, 0, 0, -1])
    for key in row:
        with pytest.raises(ValueError):
            weather_vector(dict(row, **{key: "999"}))
