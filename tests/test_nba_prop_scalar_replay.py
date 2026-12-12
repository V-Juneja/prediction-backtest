import pytest

from pp.research.replay import Leg, Order, simulate


def test_observed_fair_price_payout_is_preserved_in_cash_and_export():
    order = Order("scalar", "game", 100, 200, (Leg("contract", "no", 0.2, 0.31),))
    stats, rows = simulate([order], bankroll=10000, event_cap=100, contracts=100)
    assert stats["net"] == pytest.approx(9.88)
    assert rows[0]["payout"] == pytest.approx(31)
    assert rows[0]["legs_detail"][0]["unit_exit_value"] == pytest.approx(0.31)
