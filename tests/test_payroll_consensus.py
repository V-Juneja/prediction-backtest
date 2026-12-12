import pytest

from scripts.extract_payroll_consensus import jobs
from scripts.kalshi_payroll_consensus_model import build, probability


def test_jobs_units_and_strict_empirical_probability():
    assert jobs("-20,537K") == -20537000
    assert jobs("2.509M") == 2509000
    assert probability(100, [0] * 30, 100) == pytest.approx(0.5 / 31)
    assert probability(100, [0] * 30, 99) == pytest.approx(30.5 / 31)
    with pytest.raises(ValueError):
        probability(100, [0] * 29, 100)
    with pytest.raises(ValueError):
        jobs("1.5%")


def test_calibration_availability_and_minimum_history():
    current = {
        "target": "2026-09",
        "decision": 100,
        "calendar_available": 90,
        "consensus_jobs": 100,
        "control_jobs": 200,
        "calendar_sha256": "x",
    }
    rows = [
        {
            "target": f"{2020 + i // 12}-{i % 12 + 1:02d}",
            "available": 50,
            "consensus_error": i,
            "control_error": -i,
        }
        for i in range(30)
    ]
    assert build(current, rows, "calendar_consensus_empirical")["center"] == 100
    assert build(current, rows, "previous_first_print_empirical_control")["errors"] == [
        -i for i in range(30)
    ]
    rows[-1]["available"] = 101
    assert build(current, rows, "calendar_consensus_empirical") is None
    current["calendar_available"] = 101
    with pytest.raises(ValueError, match="unavailable"):
        build(current, rows, "calendar_consensus_empirical")
