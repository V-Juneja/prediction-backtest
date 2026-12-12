import math

import pytest

from scripts.nba_prop_probability import expected_minutes, lower_payoffs, tail


def test_at_least_threshold_includes_equal_integer_count():
    assert tail(1, 1, 1) == pytest.approx(1 - math.exp(-1))
    assert tail(1, 2, 1) == pytest.approx(0.5)
    assert tail(0, 1, 1) == 0


def test_no_play_lower_bounds_cover_all_fair_price_settlements_without_complements():
    bound = lower_payoffs(0.5, 0.6)
    assert bound == pytest.approx({"yes": 0.3, "no": 0.2})
    for q in (0, 0.2, 0.5, 0.9, 1):
        assert 0.5 * 0.6 + 0.5 * q >= bound["yes"]
        assert 0.5 * 0.4 + 0.5 * (1 - q) >= bound["no"]
    assert lower_payoffs(0, 1) == {"yes": 0, "no": 0}


def test_conditional_cap_does_not_assign_low_participation_player_full_minutes():
    means = {str(i): 30 for i in range(10)}
    p = {str(i): 1.0 for i in range(10)}
    p["0"] = 0.01
    minutes = expected_minutes(means, p)
    assert sum(minutes.values()) == pytest.approx(240)
    assert minutes["0"] <= 0.48
    with pytest.raises(ValueError):
        expected_minutes({str(i): 30 for i in range(6)}, {str(i): 0.5 for i in range(6)})
