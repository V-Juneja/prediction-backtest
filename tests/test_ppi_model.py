from copy import deepcopy
from datetime import UTC, datetime

from pathlib import Path
from scripts.kalshi_holiday_filter import parse_calendar
from scripts.kalshi_ppi_model import decision, forecast, holidays, vector


def test_federal_calendar_matches_cached_publisher_and_holiday_abstains():
    # Public, scoped fixture; an offline test must not depend on a private cache.
    payload = (Path(__file__).parent / "fixtures/opm_holidays_2021_2026.html").read_text()
    official = {d for d in parse_calendar(payload) if "2021-01-01" <= d <= "2026-12-31"}
    computed = {d for d in holidays() if "2021-01-01" <= d <= "2026-12-31"}
    assert official == computed
    assert decision("2026-11-12", holidays()) is None
    assert (
        datetime.fromtimestamp(decision("2026-11-16", holidays()), UTC).isoformat()
        == "2026-11-13T12:00:00+00:00"
    )


def test_vector_never_uses_later_revised_snapshot_or_public_target():
    obs = {"2025-10": "100", "2025-11": "101", "2025-12": "102", "2026-01": "103"}
    data = {
        s: [
            {"available": 100, "vintage": "2026-02-10", "observations": deepcopy(obs)},
            {
                "available": 300,
                "vintage": "2026-03-10",
                "observations": dict(obs, **{"2026-01": "999", "2026-02": "1000"}),
            },
        ]
        for s in ["PPIFIS", "PPIDES", "WPSID61"]
    }
    v = vector("2026-02", 200, data)
    assert set(v["source_vintages"].values()) == {"2026-02-10"}
    assert abs(v["features"][0] - 100 / 102) < 1e-10
    assert vector("2026-02", 400, data) is None


def test_training_excludes_future_label_and_current_target():
    current = {"target": "2026-02", "decision": 200, "features": [1, 2, 3, 4, 5]}
    history = [
        dict(current, target="2025-12", label_available=100, label=1),
        dict(current, target="2026-01", label_available=300, label=999),
        dict(current, label_available=100, label=999),
    ]
    spec = {"training_window_months": 84, "minimum_training_rows": 1, "ridge_alpha": 10}
    r = forecast(current, history, "last_change_control", spec)
    assert r["training_targets"] == ["2025-12"]
    assert r["raw_mean"] == 1
