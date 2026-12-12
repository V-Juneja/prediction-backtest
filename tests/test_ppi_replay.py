from scripts.kalshi_ppi_replay import replay


def test_first_common_quote_abstains_instead_of_hunting_future_edge():
    e = {
        "target": "2024-10",
        "event": "E",
        "decision": 0,
        "contracts": [{"ticker": "T", "threshold": "2.0"}],
    }
    f = {
        "target": "2024-10",
        "model": "M",
        "decision": 0,
        "source_vintages": {"PPIFIS": "2024-10-10"},
        "calibrated": {"mean": 2.05, "sigma": 0.1, "calibration_targets": ["2024-09"]},
    }
    quotes = {"T": {3600: (0.48, 0.52), 7200: (0.01, 0.02)}}
    orders, predictions, _ = replay(
        [e], {"T": {"result": "yes"}}, quotes, [f], {"models": ["M"], "minimum_net_edge": 0.05}
    )
    assert not orders
    assert len(predictions) == 1
    assert predictions[0]["entry"] == 3600
