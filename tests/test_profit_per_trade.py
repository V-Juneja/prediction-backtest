import pytest

from scripts.kalshi_profit_per_trade import summarize


def test_pooled_mean_weights_trades_not_period_means():
    earlier = [{"net": 97.66 / 7, "cost": 20, "event": str(i)} for i in range(7)]
    later = [{"net": 199.23 / 4, "cost": 25, "event": str(i + 7)} for i in range(4)]
    r = summarize(earlier + later)
    assert r["trades"] == 11
    assert r["net"] == pytest.approx(296.89)
    assert r["mean_net_per_trade"] == pytest.approx(26.99)


def test_no_trades_does_not_become_a_zero_mean():
    with pytest.raises(ValueError):
        summarize([])
