import pytest

from scripts.kalshi_poll_fundamentals_model import captured_forecast, margin


def test_two_party_normalization_matches_fundamental_scale():
    assert margin(48, 32) == 20
    assert margin(32, 48) == -20
    with pytest.raises(ValueError):
        margin(0, 0)
    with pytest.raises(ValueError):
        margin(float("nan"), 30)


def test_capture_receipt_beats_claimed_prediction_date():
    captures = [
        {"raw_sha256": "a", "rows": [{"available": 100, "prediction_date": "2024-07-25"}]},
        {"raw_sha256": "b", "rows": [{"available": 200, "prediction_date": "2024-10-30"}]},
    ]
    assert captured_forecast(captures, 99) is None
    assert captured_forecast(captures, 199)["raw_sha256"] == "a"
    assert captured_forecast(captures, 200)["raw_sha256"] == "b"
