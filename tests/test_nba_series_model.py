import math

import pytest

from scripts.kalshi_nba_series_model import distribution, payoff


def test_fair_series_terminal_distribution_and_total_games():
    d = distribution([0.5] * 7)
    assert math.isclose(sum(d.values()), 1)
    assert math.isclose(sum(p for (a, b), p in d.items() if a == 4), 0.5)
    assert math.isclose(d[(4, 0)], 1 / 16)
    assert math.isclose(sum(p for (a, b), p in d.items() if a + b == 7), 20 / 64)


def test_completed_and_impossible_states():
    assert distribution([0.3] * 7, 4, 2) == {(4, 2): 1}
    with pytest.raises(ValueError):
        distribution([0.5] * 7, 4, 4)
    with pytest.raises(ValueError):
        distribution([float("nan")] * 7)


def test_strict_spread_and_score_team_orientation():
    c = {"teams": ["A", "B"], "team": "B", "kind": "score", "losing_wins": 2}
    assert payoff(c, (2, 4)) == 1
    assert payoff(c, (4, 2)) == 0
    c.update(kind="spread", threshold=2.5)
    assert payoff(c, (1, 4)) == 1
    assert payoff(c, (2, 4)) == 0
