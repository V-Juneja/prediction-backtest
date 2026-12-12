from copy import deepcopy

from scripts.kalshi_gdpnow_replay import decision, estimate, replay


def test_quarter_end_cutoffs_handle_year_rollover():
    from datetime import UTC, datetime

    assert decision("2025Q4") == int(datetime(2026, 1, 1, 12, tzinfo=UTC).timestamp())
    assert decision("2026Q1") == int(datetime(2026, 4, 1, 12, tzinfo=UTC).timestamp())


def history():
    return [
        {
            "target": f"{2020 + i // 4}Q{i % 4 + 1}",
            "actual": i + 1,
            "forecast": i,
            "release_available": i * 100,
        }
        for i in range(10)
    ]


def test_current_and_future_labels_cannot_change_forecast():
    rows = history()
    e = {"target": rows[6]["target"], "decision": 650}
    spec = {"lookback_quarters": 3, "minimum_sigma_percentage_points": 0.5}
    altered = deepcopy(rows)
    for r in altered[6:]:
        r["actual"] = -999
    for model in ("gdpnow_bias_corrected", "last_advance_control"):
        assert estimate(e, rows, model, spec) == estimate(e, altered, model, spec)
    # An unavailable earlier release cannot enter calibration.
    altered = deepcopy(rows)
    altered[5]["release_available"] = 9999
    altered[5]["actual"] = -999
    assert rows[5]["target"] not in estimate(e, altered, "gdpnow_bias_corrected", spec)[2]


def test_no_later_quote_fishing_when_first_time_has_no_edge():
    rows = history()
    e = {"target": rows[6]["target"], "decision": 650, "event": "E", "tickers": [("T", 7)]}
    spec = {
        "lookback_quarters": 3,
        "minimum_sigma_percentage_points": 0.5,
        "models": ["gdpnow_bias_corrected"],
        "minimum_net_edge": 0.05,
    }
    quotes = {"T": {4250: (0.46, 0.50), 7850: (0.01, 0.02)}}
    orders, predictions, _ = replay([e], {"T": {"result": "no"}}, quotes, rows, spec)
    assert not orders
    assert len(predictions) == 1
    assert predictions[0]["entry"] == 4250
