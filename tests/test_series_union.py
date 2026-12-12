import pytest

from scripts.kalshi_series_union import certificate, payouts, single_unit_cost


def test_normal_union_certificate_and_exception_counterexamples():
    c = certificate()
    assert c["normal_minima"] == [4, 1]
    assert all(s["payoffs"] == (4, 1) for s in c["normal_states"])
    assert c["exception_stress"][0]["payoffs"][1] == 0
    assert c["exception_stress"][1]["payoffs"][0] == 2.5


def test_disjointness_is_required_and_invalid_fractions_rejected():
    # A generic OR may have multiple true constituents. The four-dollar
    # certificate is specifically for mutually exclusive exact scorelines.
    assert payouts(1, [1, 1, 1, 1])[0] == 1
    with pytest.raises(ValueError):
        payouts(1, [0, 0, 0, 2])


def test_fee_screen_rounds_each_single_contract_order():
    assert single_unit_cost([0.99]) == 1.0
    assert single_unit_cost([0.01] * 5) == pytest.approx(0.10)
