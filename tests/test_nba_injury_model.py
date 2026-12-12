import pytest

from scripts.audit_nba_injury_contracts import PATTERN
from scripts.kalshi_nba_injury_model import allocate


def test_minute_allocation_caps_star_and_redistributes_full_team_budget():
    result = allocate({"star": 1000, **{str(i): 1 for i in range(8)}})
    assert sum(result.values()) == pytest.approx(240)
    assert result["star"] == 48
    assert max(result.values()) <= 48
    with pytest.raises(ValueError):
        allocate({str(i): 1 for i in range(4)})


def test_both_legacy_vs_and_at_full_game_rules_are_recognized():
    for connector in ("vs", "at"):
        rule = f"If Detroit wins the Miami {connector} Detroit professional basketball game originally scheduled for Jan 1, 2026, then the market resolves to Yes."
        assert PATTERN.fullmatch(rule)
    assert not PATTERN.fullmatch("If Detroit wins Q1, then the market resolves to Yes.")
