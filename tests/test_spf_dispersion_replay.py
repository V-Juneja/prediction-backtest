import pytest

from scripts.kalshi_spf_dispersion_replay import replay


def test_gdp_rounding_and_entry_before_release():
    event = {
        "event": "E",
        "target": "2026Q1",
        "decision": 0,
        "release_ts": 5000,
        "contracts": [{"ticker": "T", "threshold": "1"}],
    }
    forecast = {
        "target": "2026Q1",
        "decision": 0,
        "model": "spf_dispersion_variance",
        "forecast_mean": 1.05,
        "scale": 0.5,
        "df": 30,
        "survey_available": -1,
        "training_targets": [],
    }
    markets = {"T": {"result": "yes", "settlement_ts": "2027-01-01T00:00:00Z"}}
    spec = {"models": ["spf_dispersion_variance"], "minimum_net_edge": 0.05}
    orders, predictions, _ = replay([event], markets, {"T": {3600: (0.39, 0.4)}}, [forecast], spec)
    assert predictions[0]["p"] == pytest.approx(0.5)
    assert len(orders["spf_dispersion_variance"]) == 1
    orders, _, _ = replay([event], markets, {"T": {7200: (0.39, 0.4)}}, [forecast], spec)
    assert not orders["spf_dispersion_variance"]
