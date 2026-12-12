from copy import deepcopy
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from scripts.kalshi_intraday_weather_replay import (
    FEATURES,
    asof_features,
    empirical_probability,
    evaluate,
)
from scripts.kalshi_weather_variant_replay import forecast_max, mean_variance

NY = ZoneInfo("America/New_York")


def observation(day, hour, temp, minute=51):
    ts = int(
        datetime.combine(day, datetime.min.time(), tzinfo=NY)
        .replace(hour=hour, minute=minute)
        .timestamp()
    )
    return {"ts": ts, "temp": temp, "dewpoint": 50, "wind": 5, "direction": 90}


def test_noon_features_exclude_future_and_respect_availability_lag():
    target = datetime(2026, 6, 1).date()
    day = {"target": target.isoformat(), "forecast": 82}
    obs = [observation(target, h, 60 + h) for h in range(5, 12)]
    five = asof_features(day, obs, 5, "high")
    thirty = asof_features(day, obs, 30, "high")
    assert five["observed_extreme"] == 71 and thirty["observed_extreme"] == 70
    changed = obs + [observation(target, 14, 120), observation(target - timedelta(days=1), 23, 120)]
    assert asof_features(day, changed, 5, "high") == five
    assert five["latest_observation"] + 5 * 60 <= five["decision"]


def test_smoothed_empirical_probabilities_form_a_complete_partition():
    samples = [70, 72, 80, 90]
    assert sum(
        empirical_probability(x, samples) for x in [(None, 69), (70, 79), (80, None)]
    ) == pytest.approx(1)


def test_current_official_final_value_does_not_enter_current_prediction():
    rows = []
    markets = {}
    quotes = {}
    start = datetime(2026, 4, 1, tzinfo=UTC)
    for i in range(65):
        target = (start + timedelta(days=i)).date()
        decision = int(
            datetime.combine(target, datetime.min.time(), tzinfo=NY).replace(hour=12).timestamp()
        )
        ticker = f"H-{i}"
        features = {
            "forecast": 78.0,
            "observed_extreme": 75.0,
            "latest_temp": 75.0,
            "trend_3h": 3.0,
            "dewpoint": 55.0,
            "wind_speed": 5.0,
            "wind_sin": 1.0,
            "wind_cos": 0.0,
            "regime": "east_half",
            "decision": decision,
            "latest_observation": decision - 3600,
            "observations_used": 8,
        }
        rows.append(
            {
                "event": ticker,
                "target": target.isoformat(),
                "runtime": decision - 86400,
                "forecast": 78.0,
                "actual": 78 + i % 3,
                "resolved": decision + 86400,
                "tickers": [ticker],
                "features": features,
                "normal": 75.0,
                "decision": decision,
            }
        )
        markets[ticker] = {
            "rules_primary": "greater than 78",
            "result": "yes" if i % 3 else "no",
            "close_time": datetime.fromtimestamp(decision + 80000, UTC).isoformat(),
            "settlement_ts": datetime.fromtimestamp(decision + 86400, UTC).isoformat(),
        }
        quotes[ticker] = {decision + 3600: (0.49, 0.51, 100)}
    _, base, _ = evaluate(rows, markets, quotes, 30, "high")
    changed = deepcopy(rows)
    changed[-1]["actual"] = 120
    _, altered, _ = evaluate(changed, markets, quotes, 30, "high")
    assert base and [(r["model"], r["event"], r["p"]) for r in base] == [
        (r["model"], r["event"], r["p"]) for r in altered
    ]
    assert not {"actual", "outcome", "resolved"}.intersection(FEATURES)


def test_forecast_parser_rejects_future_model_run():
    target = "2026-06-01"
    run = int(datetime(2026, 5, 31, 12, tzinfo=UTC).timestamp())
    rows = [
        {"runtime_utc": "2026-05-31T12:00:00", "ftime_utc": "2026-06-01T18:00:00", "tmp": 80},
        {"runtime_utc": "2026-06-01T00:00:00", "ftime_utc": "2026-06-01T18:00:00", "tmp": 120},
    ]
    assert forecast_max(rows, target, run) == 80


def test_future_forecast_update_and_current_outcome_do_not_enter_ensemble():
    train = [
        {"forecast": 75 + i % 3, "nam": 76 + i % 3, "update": 77 + i % 3, "actual": 78 + i % 3}
        for i in range(35)
    ]
    day = {"forecast": 79, "nam": 80, "update": 81, "actual": 82}
    original = mean_variance(day, train, "ensemble")
    day.update(update=120, actual=-20)
    assert mean_variance(day, train, "ensemble") == original
