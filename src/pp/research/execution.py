"""Depth-aware sequential fill scenarios, not historical execution verification.

A book is external displayed liquidity available after a leg's assumed latency.
Callers must supply that data; candles cannot be converted into these books.
"""

from dataclasses import dataclass
from itertools import pairwise
from math import isfinite


@dataclass(frozen=True)
class Book:
    observed_at: float
    asks: tuple[tuple[float, int], ...]

    def __post_init__(self):
        if not isfinite(self.observed_at):
            raise ValueError("book timestamp must be finite")
        for price, size in self.asks:
            if not isfinite(price) or not 0 < price < 1:
                raise ValueError("ask price must be inside (0, 1)")
            if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
                raise ValueError("displayed sizes must be positive integers")


def sequential_fok(books, limits, units, arrival_times, *, max_age=1.0):
    """Model per-leg fill-or-kill orders at supplied arrival-time snapshots.

    Each leg is FOK but the bundle is NOT atomic. Failure on a later leg leaves
    earlier fills exposed; no invented unwind price or realized P&L is returned.
    Books must already be for the desired side (YES or NO), without own orders.
    """
    if isinstance(units, bool) or not isinstance(units, int) or units <= 0:
        raise ValueError("units must be a positive integer")
    if not books or len(books) != len(limits) or len(books) != len(arrival_times):
        raise ValueError("one book, limit and arrival time per leg required")
    if not isfinite(max_age) or max_age < 0:
        raise ValueError("max_age must be nonnegative")
    if any(not isfinite(t) for t in arrival_times) or any(
        b < a for a, b in pairwise(arrival_times)
    ):
        raise ValueError("arrival times must be finite and chronological")
    if any(not isfinite(p) or not 0 < p < 1 for p in limits):
        raise ValueError("limits must be inside (0, 1)")
    fills = []
    for i, (book, limit, arrived) in enumerate(zip(books, limits, arrival_times)):
        if book is None or not 0 <= arrived - book.observed_at <= max_age:
            failure = "missing_stale_or_future_book"
            break
        levels = sorted((p, n) for p, n in book.asks if p <= limit)
        if sum(n for _, n in levels) < units:
            failure = "insufficient_displayed_depth"
            break
        remaining, cost = units, 0.0
        for price, size in levels:
            used = min(remaining, size)
            cost += used * price
            remaining -= used
            if remaining == 0:
                break
        fills.append({"leg": i, "units": units, "cost_before_fees": cost,
                      "average_price": cost / units})
    else:
        failure = None
    return {"mode": "DISPLAYED_DEPTH_SCENARIO_NOT_VERIFIED_EXECUTION",
            "all_legs_filled": len(fills) == len(books),
            "unhedged": 0 < len(fills) < len(books), "fills": fills,
            "failure": failure, "realized_profit": None}
