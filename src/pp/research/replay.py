"""Small quote-aware, cash-funded order replay for settlement and timed exits.

Orders are research hypotheses. Candle closes do not establish executable fills.
No position is re-sized after observing its payoff. Costs cannot be clipped away.
"""

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Leg:
    ticker: str
    side: str
    price: float
    payout: float


@dataclass(frozen=True)
class Order:
    strategy: str
    event: str
    entered: int
    exited: int
    legs: tuple[Leg, ...]
    exit_is_trade: bool = False
    forecast_win_probability: float | None = None


def fee(price, contracts=100, multiplier=1):
    """Generic taker sensitivity; not an audited historical series fee schedule."""
    return (
        math.ceil(multiplier * 0.07 * contracts * price * (1 - price) * 100 - 1e-10)
        / 100
        / contracts
    )


def validate(order):
    if not order.legs or order.exited <= order.entered:
        raise ValueError("Exit must be after entry")
    for leg in order.legs:
        if leg.side not in ("yes", "no") or not 0 < leg.price < 1 or not 0 <= leg.payout <= 1:
            raise ValueError("Invalid leg")


def simulate(
    orders,
    bankroll=10000.0,
    event_cap=100.0,
    contracts=100,
    fee_multiplier=1.0,
    slippage=0.0,
    kelly_fraction=None,
    per_contract_fraction=0.02,
):
    """Fund whole equal-unit bundles; maintain event exposure until exit.

    Limit event committed cash to event_cap, and each order to contracts units.
    Bootstrap event returns separately; this replay itself makes no inference.
    """
    if kelly_fraction is not None and (
        not np.isfinite(kelly_fraction) or not 0 <= kelly_fraction <= 1
    ):
        raise ValueError("Invalid Kelly fraction")
    if not np.isfinite(per_contract_fraction) or not 0 <= per_contract_fraction <= 1:
        raise ValueError("Invalid per-contract fraction")
    cash = bankroll
    opened = []
    exposure = defaultdict(float)
    rows = []
    seq = 0
    equity = [bankroll]
    skipped = 0

    def settle(now):
        nonlocal cash
        while opened and opened[0][0] <= now:
            _, _, event, cost, payout = heapq.heappop(opened)
            cash += payout
            if cash < -1e-8:
                raise ValueError("Exit fees require unavailable cash; replay cannot borrow")
            exposure[event] -= cost
            equity.append(cash + sum(x[3] for x in opened))

    for order in sorted(
        orders, key=lambda x: (x.entered, x.event, tuple(l.ticker for l in x.legs))
    ):
        validate(order)
        settle(order.entered)
        unit = sum(l.price + fee(l.price, contracts, fee_multiplier) + slippage for l in order.legs)
        budget = min(cash, event_cap - exposure[order.event])
        if kelly_fraction is not None:
            p = order.forecast_win_probability
            if (
                order.exit_is_trade
                or len(order.legs) != 1
                or p is None
                or not np.isfinite(p)
                or not 0 <= p <= 1
            ):
                raise ValueError(
                    "Kelly requires a single settlement leg and an as-of win probability"
                )
            equity_now = cash + sum(x[3] for x in opened)
            fraction = max(0.0, kelly_fraction * (p - unit) / (1 - unit)) if unit < 1 else 0.0
            budget = min(budget, equity_now * min(fraction, per_contract_fraction))
        units = min(contracts, math.floor(budget / unit + 1e-9))
        if units <= 0:
            skipped += 1
            continue

        # Recompute cent-rounded fee at actual filled size after cash/event sizing.
        def actual_cost(n, legs=order.legs):
            return n * sum(l.price + fee(l.price, n, fee_multiplier) + slippage for l in legs)

        while units and actual_cost(units) > budget + 1e-9:
            units -= 1
        if units <= 0:
            skipped += 1
            continue
        cost = actual_cost(units)
        payout = sum(
            (l.payout - fee(l.payout, units, fee_multiplier) - slippage)
            if order.exit_is_trade
            else l.payout
            for l in order.legs
        )
        paid = units * payout
        cash -= cost
        exposure[order.event] += cost
        seq += 1
        heapq.heappush(opened, (order.exited, seq, order.event, cost, paid))
        rows.append(
            {
                "strategy": order.strategy,
                "event": order.event,
                "entered": order.entered,
                "exited": order.exited,
                "contracts": units,
                "cost": cost,
                "payout": paid,
                "net": paid - cost,
                "legs": len(order.legs),
                "tickers": "|".join(l.ticker for l in order.legs),
                "exit_is_trade": order.exit_is_trade,
                "legs_detail": [
                    {
                        "ticker": l.ticker,
                        "side": l.side,
                        "entry_price": l.price,
                        "unit_exit_value": l.payout,
                    }
                    for l in order.legs
                ],
            }
        )
    settle(float("inf"))
    costs = sum(r["cost"] for r in rows)
    drawdown = max(np.maximum.accumulate(equity) - equity) if equity else 0
    return {
        "net": cash - bankroll,
        "roi": sum(r["net"] for r in rows) / costs if costs else 0,
        "cost": costs,
        "trades": len(rows),
        "events": len({r["event"] for r in rows}),
        "max_realized_drawdown": float(drawdown),
        "skipped": skipped,
    }, rows
