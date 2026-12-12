from scripts.payroll_revision_features import vector


def fixture():
    release = {"target": "2026-04", "decision": 100}
    snapshot = {
        "available": 90,
        "vintage": "2026-04-03",
        "raw_sha256": "a",
        "observations": {"2025-12": "900", "2026-01": "1000", "2026-02": "1100", "2026-03": "1300"},
    }
    labels = {
        f"2026-{i:02d}": {
            "target": f"2026-{i:02d}",
            "available": i,
            "revision_thousands": str(i),
            "raw_sha256": str(i),
        }
        for i in (1, 2, 3)
    }
    return release, snapshot, labels


def test_future_snapshots_and_labels_cannot_enter_features():
    release, snapshot, labels = fixture()
    future = {**snapshot, "available": 101, "observations": {"2026-04": "9999"}}
    result, reason = vector(release, [snapshot, future], labels)
    assert reason is None
    assert result["features"] == [200, 100, 100, 3, 2, 1, 0]
    labels["2026-03"]["available"] = 100
    assert vector(release, [snapshot], labels)[1] == "missing_consecutive_prior_revision_labels"


def test_already_released_target_abstains():
    release, snapshot, labels = fixture()
    snapshot["observations"]["2026-04"] = "1400"
    assert vector(release, [snapshot], labels)[1] == "target_already_known_at_decision"
