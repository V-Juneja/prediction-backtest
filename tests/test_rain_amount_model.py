from copy import deepcopy
from datetime import UTC, datetime, timedelta

from scripts.kalshi_rain_amount_model import estimate, features


def test_categories_are_preserved_and_wrong_runs_missing_periods_fail():
    target = datetime(2022, 6, 8, tzinfo=UTC)
    run = target - timedelta(hours=12)
    day = {
        "target": "2022-06-08",
        "runtime": int(run.timestamp()),
        "decision": int((target + timedelta(hours=10)).timestamp()),
    }
    rows = [
        {
            "station": "KNYC",
            "model": "GFS",
            "runtime_utc": run.isoformat(),
            "ftime_utc": (target + timedelta(hours=h)).isoformat(),
            "q06": q,
            "p06": 50,
        }
        for h, q in zip((6, 12, 18, 24, 30), (0, 1, 2, 3, 5), strict=True)
    ]
    assert features(day, rows) == [0, 1, 2, 3, 5, 0.5, 0.5, 0.5, 0.5, 0.5]
    assert features(day, rows[:-1]) is None
    wrong = deepcopy(rows)
    wrong[0]["q06"] = 9
    assert features(day, wrong) is None
    wrong = deepcopy(rows)
    wrong[0]["runtime_utc"] = (run + timedelta(hours=6)).isoformat()
    assert features(day, wrong) is None


def test_current_and_future_labels_do_not_enter_neighbor_estimate():
    rows = [
        {
            "target": f"2022-06-0{i}",
            "resolved": i,
            "amount": str(i / 10),
            "features": [float(i)] * 10,
        }
        for i in range(1, 8)
    ]
    current = dict(rows[5], decision=6)
    spec = {
        "minimum_training_days": 3,
        "maximum_training_days": 10,
        "neighbors": 2,
        "climatology_shrinkage_observations": 2,
    }
    before = estimate(current, rows, "0.2", "qpf_pop_neighbors", spec)
    altered = deepcopy(rows)
    altered[5]["amount"] = altered[6]["amount"] = "99"
    assert estimate(current, altered, "0.2", "qpf_pop_neighbors", spec) == before
    assert all(t < current["target"] for t in before[1])
