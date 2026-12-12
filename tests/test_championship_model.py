import pytest

from scripts.kalshi_championship_model import (
    ORDER,
    championship_probabilities,
    known_series,
    propagate,
)
from tests.test_nba_series_inputs import games


def test_fair_bracket_and_known_elimination():
    teams = list("ABCDEFGHIJKLMNOP")
    fair = propagate(teams, lambda a, b: 0.5)
    assert sum(fair.values()) == pytest.approx(1)
    assert all(p == pytest.approx(1 / 16) for p in fair.values())
    updated = propagate(teams, lambda a, b: 1 if (a, b) == ("A", "B") else 0.5)
    assert updated["A"] == pytest.approx(1 / 8)
    assert updated["B"] == 0


def test_future_result_cannot_change_available_series_state():
    frame = games()
    cutoff = frame.iloc[0].available.timestamp()
    before = known_series(frame, cutoff)
    frame.loc[1, "home_score"] = 999
    assert known_series(frame, cutoff) == before
    assert before[("A", "B")]["wins"] == {"A": 1, "B": 0}


def test_bracket_rejects_duplicate_teams():
    with pytest.raises(ValueError):
        propagate(["A", "A"], lambda a, b: 0.5)


def test_score_conditioning_survives_full_championship_integration():
    bracket = {
        "conferences": {
            conf: {str(seed): team for seed, team in zip(ORDER, teams, strict=True)}
            for conf, teams in [("East", "ABCDEFGH"), ("West", "IJKLMNOP")]
        }
    }
    elo = {"initial": 1500, "home_advantage": 65, "scale": 400}
    states = {("A", "B"): {"wins": {"A": 4, "B": 0}, "host": "A"}}
    p = championship_probabilities(bracket, {}, states, elo, fair=True)
    assert sum(p.values()) == pytest.approx(1)
    assert p["B"] == 0
    assert p["A"] == pytest.approx(1 / 8)
