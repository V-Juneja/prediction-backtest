import pytest

from scripts.kalshi_spf_dispersion_model import forecast


def rows():
    return [
        {
            "target": f"{2000 + i // 4}Q{i % 4 + 1}",
            "release_available": i,
            "mean": 2,
            "actual": 2 + (i % 3 - 1),
            "iqr": 1 + i % 2,
        }
        for i in range(40)
    ]


def test_future_labels_do_not_enter_variance_fit():
    data = rows()
    current = {"target": "2020Q1", "decision": 35, "survey_available": 30, "mean": 2, "iqr": 1.5}
    original = forecast(current, data, "spf_dispersion_variance")
    changed = [dict(r, actual=999) if r["release_available"] >= 35 else r for r in data]
    updated = forecast(current, changed, "spf_dispersion_variance")
    assert original["forecast_mean"] == updated["forecast_mean"]
    assert original["scale"] == updated["scale"]
    assert original["variance_intercept"] >= 0 and original["dispersion_beta"] >= 0
    assert len(original["training_targets"]) == 35
    assert forecast({**current, "decision": 29}, data, "spf_mean_only_control") is None
    with pytest.raises(ValueError, match="Future"):
        forecast({**current, "survey_available": 36}, data, "spf_mean_only_control")
