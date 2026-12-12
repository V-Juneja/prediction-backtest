import pandas as pd
import pytest

from pp.data.schema import validate_markets, validate_prices
from pp.data.synthetic import make_synthetic


@pytest.mark.parametrize(
    "column,value",
    [
        ("outcome", 2),
        ("created_ts", pd.Timestamp("2030-01-01", tz="UTC")),
        ("contract_id", "invalid"),
        ("source", "other"),
        ("is_real_money", "yes"),
    ],
)
def test_bad_market(column, value):
    m, _ = make_synthetic(2)
    m[column] = m[column].astype(object)
    m.loc[0, column] = value
    with pytest.raises(ValueError):
        validate_markets(m)


def test_duplicates_and_naive():
    m, p = make_synthetic(2)
    for validator, frame in [(validate_markets, m), (validate_prices, p)]:
        with pytest.raises(ValueError):
            validator(pd.concat([frame, frame]))
    for col in ["created_ts", "scheduled_close_ts", "resolved_ts"]:
        bad = m.copy()
        bad[col] = bad[col].dt.tz_localize(None)
        with pytest.raises(ValueError):
            validate_markets(bad)
    p["ts"] = p.ts.dt.tz_localize(None)
    with pytest.raises(ValueError):
        validate_prices(p)


@pytest.mark.parametrize("value", [-0.1, 1.1, float("nan"), float("inf")])
def test_bad_price(value):
    _, p = make_synthetic(1)
    p.loc[0, "price_yes"] = value
    with pytest.raises(ValueError):
        validate_prices(p)


def test_valid_nullable_outcome():
    m, p = make_synthetic(2)
    m.loc[0, "outcome"] = float("nan")
    m.loc[0, "resolved_ts"] = pd.NaT
    validate_markets(m)
    validate_prices(p)
