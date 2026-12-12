"""Cost-aware binary Kelly sizing; stakes are dollars spent purchasing contracts."""

from dataclasses import dataclass
from typing import Literal

import numpy as np


def _finite(value: float, name: str, lo: float = 0, hi: float = np.inf) -> None:
    if np.ndim(value) != 0 or not np.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{name} must be finite and in [{lo}, {hi}]")


@dataclass(frozen=True)
class CostModel:
    """Proportional purchase fee and absolute price spread/slippage allowances."""

    fee_rate: float = 0.01
    half_spread: float = 0.01
    slippage: float = 0.005

    def __post_init__(self) -> None:
        for name in ("fee_rate", "half_spread", "slippage"):
            _finite(getattr(self, name), name)


def all_in_cost_yes(mid: float, cost: CostModel) -> float:
    """Return effective YES acquisition price, including all cost allowances."""
    _finite(mid, "mid", hi=1)
    if not isinstance(cost, CostModel):
        raise ValueError("cost must be a CostModel")  # noqa: TRY004 - public API uses ValueError
    return min(0.999, (mid + cost.half_spread + cost.slippage) * (1 + cost.fee_rate))


def all_in_cost_no(mid: float, cost: CostModel) -> float:
    """Return effective NO acquisition price."""
    _finite(mid, "mid", hi=1)
    return all_in_cost_yes(1 - mid, cost)


def kelly_binary(p_win: float, c: float) -> float:
    """Return the nonnegative Kelly fraction for a unit-payout binary contract."""
    _finite(p_win, "p_win", hi=1)
    _finite(c, "c", hi=1)
    if c == 1:
        raise ValueError("c must be less than one")
    return max(0.0, (p_win - c) / (1 - c))


def shrink_kelly(f: float, edge: float, edge_se: float) -> float:
    """Apply Baker-McHale style shrinkage for uncertainty in the estimated edge."""
    _finite(f, "f", hi=1)
    _finite(edge, "edge", lo=-1, hi=1)
    _finite(edge_se, "edge_se")
    if edge_se == 0:
        return f
    # hypot avoids overflow when standard errors are large.
    return f * (edge / np.hypot(edge, edge_se)) ** 2


@dataclass
class Position:
    """A simulated purchase; NONE has zero stake and no settlement payout."""

    side: Literal["YES", "NO", "NONE"]
    stake: float
    net_edge: float
    kelly_raw: float
    cost: float

    def __post_init__(self) -> None:
        if self.side not in {"YES", "NO", "NONE"}:
            raise ValueError("invalid position side")
        _finite(self.stake, "stake")
        _finite(self.net_edge, "net_edge", lo=-1, hi=1)
        _finite(self.kelly_raw, "kelly_raw", hi=1)
        _finite(self.cost, "cost", hi=1)
        if self.side == "NONE" and self.stake != 0:
            raise ValueError("NONE position must have zero stake")
        if self.side != "NONE" and not 0 < self.cost < 1:
            raise ValueError("purchased contracts require cost in (0, 1)")


def size_position(
    p_model: float,
    mid: float,
    bankroll: float,
    *,
    cost: CostModel,
    kelly_fraction: float,
    per_contract_cap: float,
    min_net_edge: float,
    prob_se: float = 0.0,
    max_stake_usd: float = np.inf,
) -> Position:
    """Choose the best net edge, then shrink/fraction/cap Kelly and limit dollars.

    At a zero effective acquisition price sizing is rejected: the stake-to-
    contract conversion and settlement payout would be undefined.
    """
    _finite(p_model, "p_model", hi=1)
    _finite(bankroll, "bankroll")
    _finite(kelly_fraction, "kelly_fraction", hi=1)
    _finite(per_contract_cap, "per_contract_cap", hi=1)
    _finite(min_net_edge, "min_net_edge", hi=1)
    _finite(prob_se, "prob_se")
    if np.ndim(max_stake_usd) != 0 or np.isnan(max_stake_usd) or max_stake_usd < 0:
        raise ValueError("max_stake_usd must be nonnegative (positive infinity allowed)")
    c_yes, c_no = all_in_cost_yes(mid, cost), all_in_cost_no(mid, cost)
    edge_yes, edge_no = p_model - c_yes, 1 - p_model - c_no
    side, edge, c, p_win = (
        ("YES", edge_yes, c_yes, p_model)
        if edge_yes >= edge_no
        else ("NO", edge_no, c_no, 1 - p_model)
    )
    if edge < min_net_edge:
        return Position("NONE", 0.0, edge, 0.0, c)
    if c == 0:
        raise ValueError("cannot size a zero-price contract")
    raw = kelly_binary(p_win, c)
    fraction = min(per_contract_cap, kelly_fraction * shrink_kelly(raw, edge, prob_se))
    stake = min(bankroll * fraction, max_stake_usd)
    return Position(side, stake, edge, raw, c)


def pnl(position: Position, outcome: int) -> float:
    """Settle a resolved binary outcome, including acquisition costs already paid."""
    if not isinstance(position, Position) or outcome not in (0, 1):
        raise ValueError("need a Position and binary outcome")
    position.__post_init__()
    if position.side == "NONE":
        return 0.0
    win = outcome if position.side == "YES" else 1 - outcome
    return position.stake * (win / position.cost - 1)
