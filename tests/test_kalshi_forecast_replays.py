from copy import deepcopy
from datetime import UTC, datetime

import pandas as pd
import pytest

from scripts.kalshi_nba_model_replay import GROUPS, asof_availability, matched_games
from scripts.kalshi_weather_model_replay import predict_days, probability


def test_complete_integer_weather_partition_sums_to_one():
    p = sum(probability(limits, 75, 4) for limits in [(None, 69), (70, 79), (80, None)])
    assert p == pytest.approx(1)


def test_weather_current_and_future_actuals_do_not_enter_forecast():
    days = []
    markets = {}
    quotes = {}
    start = 1735689600
    for i in range(36):
        runtime = start + i * 86400
        t = f"W{i}"
        entry = runtime + 7 * 3600
        days.append(
            {
                "event": t,
                "runtime": runtime,
                "forecast": 80,
                "actual": 80 + i % 3,
                "resolved": runtime + 48 * 3600,
                "tickers": [t],
            }
        )
        markets[t] = {
            "close_time": datetime.fromtimestamp(runtime + 40 * 3600, UTC).isoformat(),
            "settlement_ts": datetime.fromtimestamp(runtime + 48 * 3600, UTC).isoformat(),
            "rules_primary": "greater than 80",
            "result": "yes",
        }
        quotes[t] = {entry: (0.49, 0.51, 100)}
    base, _, _ = predict_days(days, markets, quotes)
    changed = deepcopy(days)
    changed[-1]["actual"] = 10000
    altered, _, _ = predict_days(changed, markets, quotes)
    assert len(base) > 0
    assert [(x["event"], x["p"], x["train_days"]) for x in base] == [
        (x["event"], x["p"], x["train_days"]) for x in altered
    ]


def test_injury_report_at_or_after_decision_is_masked():
    when = pd.Timestamp("2026-04-01T18:00:00Z")
    frame = pd.DataFrame(
        {
            "decision": [when] * 3,
            "report_snapshot_utc": [
                when - pd.Timedelta(minutes=1),
                when,
                when + pd.Timedelta(minutes=1),
            ],
            "availability_impact_diff": [1.0, 999.0, 999.0],
            "report_snapshot_available": [1, 1, 1],
        }
    )
    result = asof_availability(frame)
    assert result.report_snapshot_available.tolist() == [1, 0, 0]
    assert result.availability_impact_diff.iloc[0] == 1
    assert result.availability_impact_diff.iloc[1:].isna().all()


def test_nba_feature_allowlist_excludes_scores_and_outcomes():
    forbidden = {"home_win", "home_score", "away_score", "home_margin"}
    assert all(not forbidden.intersection(cols) for cols in GROUPS.values())


def test_nba_join_rejects_wrong_winner_and_post_tipoff_quote():
    tip = pd.Timestamp("2026-04-01T00:00:00Z")
    decision = tip - pd.Timedelta(hours=2)
    table = pd.DataFrame(
        {
            "local_date": ["26MAR31"],
            "away_team": ["NY"],
            "home_team": ["HOU"],
            "date": [tip],
            "decision": [decision],
            "home_win": [1],
        }
    )
    ticker = "KXNBAGAME-26MAR31NYKHOU-HOU"
    market = {
        "event_ticker": "KXNBAGAME-26MAR31NYKHOU",
        "result": "yes",
        "close_time": "2026-04-01T03:00:00Z",
        "settlement_ts": "2026-04-01T04:00:00Z",
    }

    def bar():
        return {"yes_bid": {"close": 0.49}, "yes_ask": {"close": 0.51}, "volume": 100}

    quotes = {
        ticker: {
            int((decision + pd.Timedelta(hours=1)).timestamp()): bar(),
            int(tip.timestamp()): bar(),
        }
    }
    matched, failures = matched_games(table, {ticker: market}, quotes)
    assert len(matched) == 1 and matched[0]["entry"] < int(tip.timestamp())
    market["result"] = "no"
    matched, failures = matched_games(table, {ticker: market}, quotes)
    assert not matched and failures["outcome_disagrees"] == 1
