import pytest

from scripts.kalshi_payroll_revision_replay import replay


def test_thousand_job_rounding_boundary_and_no_price_hunting():
    events = [
        {
            "target": "2026-04",
            "event": "E",
            "decision": 0,
            "contracts": [{"ticker": "T", "threshold_jobs": "0"}],
        }
    ]
    forecast = {
        "target": "2026-04",
        "model": "revision_ridge",
        "decision": 0,
        "mean": 0.5,
        "scale": 25,
        "df": 11,
        "snapshot_vintage": "2026-04-03",
        "calibration_targets": [],
    }
    markets = {"T": {"result": "yes", "settlement_ts": "2027-01-01T00:00:00Z"}}
    spec = {"models": ["revision_ridge"], "minimum_net_edge": 0.05}
    orders, predictions, _ = replay(events, markets, {"T": {3600: (0.39, 0.4)}}, [forecast], spec)
    assert predictions[0]["p"] == pytest.approx(0.5)
    assert len(orders["revision_ridge"]) == 1
    orders, _, _ = replay(
        events, markets, {"T": {3600: (0.49, 0.5), 7200: (0.39, 0.4)}}, [forecast], spec
    )
    assert not orders["revision_ridge"]
