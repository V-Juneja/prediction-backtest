import pytest

from pp.research.replay import Leg, Order, fee, simulate


def test_winner_loser_accounting():
    orders = [
        Order("a", "e1", 1, 5, (Leg("t1", "yes", 0.5, 1.0),)),
        Order("a", "e2", 2, 6, (Leg("t2", "no", 0.5, 0.0),)),
    ]
    result, rows = simulate(orders, bankroll=200, event_cap=100, fee_multiplier=0)
    assert result["net"] == pytest.approx(0)
    assert sum(r["net"] for r in rows) == pytest.approx(result["net"])


def test_unsettled_cash_cannot_be_reused():
    orders = [
        Order("a", "a", 1, 5, (Leg("t1", "yes", 0.5, 1.0),)),
        Order("a", "b", 2, 6, (Leg("t2", "yes", 0.5, 1.0),)),
    ]
    result, rows = simulate(orders, bankroll=50, fee_multiplier=0)
    assert len(rows) == 1
    assert result["skipped"] == 1


def test_bundle_equal_units_and_event_limit():
    legs = (Leg("lo", "yes", 0.4, 1.0), Leg("hi", "no", 0.4, 1.0))
    orders = [Order("arb", "same", 1, 5, legs), Order("arb", "same", 2, 5, legs)]
    result, rows = simulate(orders, event_cap=80, fee_multiplier=0)
    assert len(rows) == 1
    assert rows[0]["contracts"] == 100
    assert rows[0]["cost"] == 80
    assert result["net"] == 120


def test_fees_and_slippage_never_clipped():
    orders = [Order("a", "a", 1, 2, (Leg("t", "yes", 0.99, 1.0),))]
    result, _ = simulate(orders, slippage=0.02)
    assert result["net"] < 0
    assert fee(0.5) == pytest.approx(0.0175)


def test_payout_cannot_affect_purchase_size():
    def run(payout):
        return simulate([Order("a", "a", 1, 2, (Leg("t", "yes", 0.4, payout),))], bankroll=50)[1][0]

    assert run(0)["contracts"] == run(1)["contracts"]
    assert run(0)["cost"] == run(1)["cost"]


def test_invalid_lifetime_rejected():
    with pytest.raises(ValueError):
        simulate([Order("a", "e", 2, 1, (Leg("t", "yes", 0.5, 1.0),))])


def test_kelly_uses_forecast_and_current_equity_not_future_payout():
    def run(payout):
        order = Order("k", "e", 1, 2, (Leg("t", "yes", 0.5, payout),), forecast_win_probability=0.7)
        return simulate(
            [order], bankroll=1000, event_cap=100, kelly_fraction=0.25, per_contract_fraction=0.02
        )[1][0]

    loser, winner = run(0), run(1)
    assert loser["contracts"] == winner["contracts"]
    assert loser["cost"] == winner["cost"]
    assert loser["cost"] <= 20


def test_kelly_skips_negative_edge_and_rejects_missing_forecast():
    bad = Order("k", "e", 1, 2, (Leg("t", "yes", 0.6, 1),), forecast_win_probability=0.5)
    stats, rows = simulate([bad], kelly_fraction=0.25)
    assert not rows and stats["net"] == 0
    missing = Order("k", "e", 1, 2, (Leg("t", "yes", 0.6, 1),))
    with pytest.raises(ValueError):
        simulate([missing], kelly_fraction=0.25)


def test_tiny_exit_proceeds_do_not_hide_fees():
    order = Order("tiny", "e", 1, 2, (Leg("t", "yes", 0.5, 0.0001),), exit_is_trade=True)
    stats, rows = simulate([order], bankroll=100, contracts=1)
    assert rows[0]["payout"] == pytest.approx(-0.0099)
    assert stats["net"] == pytest.approx(-0.5299)
    with pytest.raises(ValueError, match="cannot borrow"):
        simulate([order], bankroll=0.52, contracts=1)
