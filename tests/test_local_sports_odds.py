import pytest

from scripts.audit_local_sports_odds import implied


def test_american_odds_and_vig_normalization():
    assert implied(-200) == pytest.approx(2 / 3)
    assert implied(200) == pytest.approx(1 / 3)
    a, b = implied(-110), implied(-110)
    assert a + b > 1
    assert a / (a + b) == 0.5
    for value in (0, 50, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            implied(value)
