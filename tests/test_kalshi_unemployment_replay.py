from copy import deepcopy

import pytest

from scripts.kalshi_unemployment_replay import estimate, prepare, replay


def spec():
    return {
        "lookback_months": 3,
        "minimum_sigma_percentage_points": 0.1,
        "models": ["last_value", "trailing_mean_control"],
        "rounding_boundary_percentage_points": 0.05,
        "minimum_net_edge": 0.05,
    }


def test_forecast_uses_only_older_settled_labels():
    current = {"target": "2026-04", "decision": 100, "actual": 99}
    past = [
        {"target": f"2026-0{i}", "resolved": i, "actual": value}
        for i, value in enumerate([4.0, 4.1, 4.2], 1)
    ]
    future = {"target": "2026-03", "resolved": 101, "actual": 99}
    expected = estimate(current, past, "last_value", spec())
    assert expected == pytest.approx((4.2, 0.1, 3))
    assert (
        estimate(current, [*past, current | {"resolved": 1}, future], "last_value", spec())
        == expected
    )
    current["actual"] = 0
    future["actual"] = 0
    assert (
        estimate(current, [*past, current | {"resolved": 1}, future], "last_value", spec())
        == expected
    )


def test_rule_parser_checks_target_and_outcome():
    m = {
        "ticker": "U3-26APR-T4.1",
        "event_ticker": "U3-26APR",
        "expiration_value": "4.2%",
        "settlement_ts": "2026-05-08T15:00:00Z",
        "result": "yes",
        "rules_primary": "If the unemployment rate (U-3) is above 4.1% in April 2026 then the market resolves to Yes.",
    }
    events, _invalid = prepare({m["ticker"]: m})
    assert len(events) == 1
    assert events[0]["actual"] == 4.2
    wrong = deepcopy(m)
    wrong["result"] = "no"
    assert prepare({m["ticker"]: wrong})[1]["label_rule_conflict"] == 1
    wrong = deepcopy(m)
    wrong["rules_primary"] = wrong["rules_primary"].replace("April", "May")
    assert prepare({m["ticker"]: wrong})[1]["unsupported_rule"] == 1


def test_no_later_quote_search_when_first_entry_has_no_edge():
    # At the first quote both fair prices equal their side asks plus spread.
    # A much cheaper later quote must not be selected retrospectively.
    config = spec()
    config["models"] = ["last_value"]
    config["rounding_boundary_percentage_points"] = 0
    histories = [
        {
            "event": f"past{i}",
            "target": f"2026-0{i}",
            "decision": i,
            "resolved": i,
            "actual": 4.0,
            "tickers": [],
        }
        for i in range(1, 4)
    ]
    current = {
        "event": "current",
        "target": "2026-04",
        "decision": 100,
        "resolved": 100000,
        "actual": 4.0,
        "tickers": [("T", 4.0)],
    }
    market = {"result": "no", "settlement_ts": "1970-01-02T03:46:40Z"}
    quotes = {"T": {3700: (0.49, 0.51, 10), 7300: (0.09, 0.11, 10)}}
    orders, predictions, _ = replay([*histories, current], {"T": market}, quotes, config)
    assert not orders
    assert {p["entry"] for p in predictions} == {3700}


def test_monthly_random_walk_abstains_on_missing_or_stale_month():
    config = spec()
    history = [
        {"target": target, "resolved": 1, "actual": 4.0}
        for target in ("2026-01", "2026-02", "2026-04")
    ]
    event = {"target": "2026-05", "decision": 100}
    assert estimate(event, history, "last_value", config) is None
    history[-1]["target"] = "2026-03"
    assert estimate(event, history, "last_value", config) is None
