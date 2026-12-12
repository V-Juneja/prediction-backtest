from datetime import UTC, datetime

import pytest

from scripts.kalshi_settlement_risk import metric


def row(start, end, net):
    return {
        "entered": int(datetime(2026, 1, start, tzinfo=UTC).timestamp()),
        "exited": int(datetime(2026, 1, end, tzinfo=UTC).timestamp()),
        "net": net,
        "event": "E",
    }


def test_idle_days_count_but_are_not_invented_settlement_dates():
    r = metric([row(1, 5, 100)], 10000)
    assert r["calendar_days"] == 5
    assert r["settlement_days"] == 1
    assert r["daily_book_returns"] == [0, 0, 0, 0, 0.01]
    assert not r["passes_descriptive_sample_gate"]


def test_same_day_exits_are_one_return_and_flat_series_has_no_ratio():
    r = metric([row(1, 2, 100), row(1, 2, -50)], 10000)
    assert r["daily_book_returns"] == [0, 0.005]
    assert r["settlement_days"] == 1
    assert metric([row(1, 2, 0)])["annualized_settlement_sharpe_proxy"] is None


def test_later_returns_use_prior_book_equity():
    r = metric([row(1, 2, 100), row(2, 3, -50)], 10000)
    assert r["daily_book_returns"][-1] == pytest.approx(-50 / 10100)
