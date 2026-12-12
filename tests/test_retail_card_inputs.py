import math

from scripts.retail_card_inputs import card_feature, monthly_levels, select


def test_version_selection_never_uses_future_commit():
    versions = [{"sha": "a", "available": 10}, {"sha": "b", "available": 20}]
    assert select(versions, 9) is None
    assert select(versions, 19)["sha"] == "a"


def test_adjacent_months_and_staleness_are_required():
    rows = [
        {"date": "2025-12-31", "month": "2025-12", "frequency": "m", "level": 1},
        {"date": "2026-01-31", "month": "2026-01", "frequency": "m", "level": 1.1},
    ]
    feature = card_feature(rows, "2026-04")
    assert feature["lag"] == 3
    assert math.isclose(feature["growth"], 100 * math.log(1.1))
    assert card_feature(rows, "2026-05") is None
    assert card_feature(rows[1:], "2026-01") is None


def test_partial_month_and_mixed_frequency_fail_closed():
    rows = [
        {"date": f"2026-01-{day:02d}", "month": "2026-01", "frequency": "w", "level": 1}
        for day in [7, 14, 21]
    ]
    assert monthly_levels(rows) == {"2026-01": 1}
    assert monthly_levels(rows[:2]) == {}
    rows[0]["frequency"] = "d"
    assert monthly_levels(rows) == {}
    assert (
        monthly_levels([{"date": "2026-01-30", "month": "2026-01", "frequency": "m", "level": 1}])
        == {}
    )
