from decimal import Decimal

import pytest

from scripts.verify_kalshi_trade_inputs import price, taker_fee


def test_currency_rounding_is_per_order_and_prices_have_four_decimal_ticks():
    assert taker_fee(Decimal(".5"), 1) == Decimal(".02")
    assert taker_fee(Decimal(".5"), 100) == Decimal("1.75")
    assert price(1 - 0.8) == Decimal(".2000")


def test_missing_and_nonfinite_prices_fail_closed():
    for value in (None, "NaN", "Infinity", 2, -0.1):
        with pytest.raises(ValueError):
            price(value)
