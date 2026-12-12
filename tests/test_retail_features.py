import math

from scripts.extract_retail_features import component_features


def test_components_require_target_auto_and_three_weeks_each_month():
    auto = [["2026-01-01", "10"], ["2026-02-01", "11"]]
    fuel = [
        [f"2026-{month}-{day:02d}", price]
        for month, price in [("01", "2"), ("02", "3")]
        for day in (2, 9, 16)
    ]
    result = component_features(auto, fuel, "2026-02")
    assert math.isclose(result[0], 100 * math.log(1.1))
    assert math.isclose(result[1], 100 * math.log(1.5))
    assert component_features(auto[:-1], fuel, "2026-02") is None
    assert component_features(auto, fuel[:-1], "2026-02") is None


def test_missing_values_do_not_count_as_weekly_observations():
    auto = [["2026-01-01", "10"], ["2026-02-01", "."]]
    assert component_features(auto, [], "2026-02") is None
