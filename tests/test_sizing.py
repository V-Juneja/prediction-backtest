"""Cost realism, ordered sizing constraints, settlement, and bad inputs."""

import numpy as np
import pytest

from pp.sizing import (
    CostModel,
    Position,
    all_in_cost_no,
    all_in_cost_yes,
    kelly_binary,
    pnl,
    shrink_kelly,
    size_position,
)

ZERO = CostModel(0, 0, 0)
DEFAULTS = {"cost": ZERO, "kelly_fraction": 0.5, "per_contract_cap": 1.0, "min_net_edge": 0.01}


def size(p=0.6, mid=0.5, bankroll=1000, **kwargs):
    return size_position(p, mid, bankroll, **(DEFAULTS | kwargs))


def test_kelly_and_shrinkage():
    assert kelly_binary(0.6, 0.5) == pytest.approx(0.2)
    assert kelly_binary(0.4, 0.5) == 0
    assert kelly_binary(1, 0.5) == 1
    assert shrink_kelly(0.2, 0, 0) == 0.2
    assert shrink_kelly(0.2, 0, 0.1) == 0
    assert shrink_kelly(0.2, 0.1, 0.1) == pytest.approx(0.1)


def test_sizing_order_and_caps():
    position = size()
    assert position.side == "YES"
    assert position.stake == pytest.approx(100)
    assert position.kelly_raw == pytest.approx(0.2)
    assert position.net_edge == pytest.approx(0.1)
    # Shrink .2 by 1/2, fractional Kelly by 1/2, cap fraction .03, then $20.
    assert size(prob_se=0.1).stake == pytest.approx(50)
    assert size(prob_se=0.1, per_contract_cap=0.03).stake == pytest.approx(30)
    assert size(prob_se=0.1, per_contract_cap=0.03, max_stake_usd=20).stake == 20
    assert size(per_contract_cap=0.02).stake == 20
    assert size(bankroll=0).stake == 0
    assert size(max_stake_usd=0).stake == 0
    assert size(kelly_fraction=0).stake == 0


def test_costs_side_and_min_edge():
    assert size(p=0.4).side == "NO"
    assert size(p=0.505).side == "NONE"
    assert size(p=0.625, min_net_edge=0.125).side == "YES"
    costs = CostModel()
    assert all_in_cost_yes(0.5, costs) == pytest.approx(0.515 * 1.01)
    assert all_in_cost_no(0.3, costs) == all_in_cost_yes(0.7, costs)
    assert all_in_cost_yes(1, costs) == 0.999
    assert size(cost=costs).net_edge < size().net_edge
    assert size(cost=costs).stake < size().stake
    assert size(p=0.53, cost=costs, min_net_edge=0.02).side == "NONE"
    assert size(p=0).side == "NO"
    assert size(p=1).side == "YES"


def test_pnl():
    yes, no = size(), size(p=0.4)
    assert pnl(yes, 1) == pytest.approx(yes.stake)
    assert pnl(yes, 0) == -yes.stake
    assert pnl(no, 0) == pytest.approx(no.stake)
    assert pnl(no, 1) == -no.stake
    assert pnl(size(p=0.5), 0) == 0
    charged = size(cost=CostModel())
    assert pnl(charged, 1) == pytest.approx(charged.stake * (1 / charged.cost - 1))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"p": np.nan},
        {"p": 1.1},
        {"mid": -0.1},
        {"bankroll": -1},
        {"cost": None},
        {"kelly_fraction": 2},
        {"per_contract_cap": -1},
        {"min_net_edge": -1},
        {"prob_se": -1},
        {"max_stake_usd": -1},
        {"max_stake_usd": np.nan},
    ],
)
def test_invalid_sizing(kwargs):
    with pytest.raises(ValueError):
        size(**kwargs)


def test_invalid_math_and_positions():
    for args in ((0.6, 1), (0.6, -0.1), (np.nan, 0.5)):
        with pytest.raises(ValueError):
            kelly_binary(*args)
    with pytest.raises(ValueError):
        shrink_kelly(0.2, 0.1, -0.1)
    with pytest.raises(ValueError):
        CostModel(slippage=-1)
    with pytest.raises(ValueError):
        Position("bad", 1, 0.1, 0.2, 0.5)
    with pytest.raises(ValueError):
        Position("YES", 1, 0.1, 0.2, 0)
    with pytest.raises(ValueError):
        size(p=1, mid=0)
    with pytest.raises(ValueError):
        pnl(size(), 2)
