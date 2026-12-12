"""Frozen reference outputs and all three loops of the faithful AEC port."""

import numpy as np
import pytest

from pp.aec import AdaptiveEdgeControl, AdaptiveInstinct


def test_original_source_golden_trace():
    # Recorded read-only from the original file, not derived from this port.
    expected = {
        20: 1.0,
        61: 1.0,
        100: 1.0,
        150: 1.0,
        160: 0.5931757801003601,
        180: 0.5133987805622316,
        200: 0.42542980247753764,
        300: 0.0,
        400: 0.0,
        450: 0.0,
        550: 1.0,
        700: 1.0,
    }
    aec = AdaptiveEdgeControl()
    for n in range(1, 701):
        r = 0.01 if n <= 150 or n > 400 else -0.02
        multiplier = aec.update(r, 0 if n % 37 == 0 else 1)
        assert 0 <= multiplier <= 1
        assert multiplier == aec.multiplier()
        if n in expected:
            assert multiplier == pytest.approx(expected[n], abs=1e-14)
    assert len(aec.history()) == 700
    assert aec.history()[-1][0] == 700 - 700 // 37
    aec.history().clear()
    assert len(aec.history()) == 700


def test_positive_negative_and_original_warmup():
    positive, negative = AdaptiveEdgeControl(), AdaptiveEdgeControl()
    for i in range(500):
        p, n = positive.update(0.01, 1), negative.update(-0.01, 1)
        if i < 20:
            assert p == n == 1  # Original controller, not fallback EWMA-z warmup.
    assert p == pytest.approx(1)
    assert n == 0
    assert AdaptiveInstinct is AdaptiveEdgeControl


def test_inactive_zero_and_custom_parameters():
    aec = AdaptiveEdgeControl(gmax=0.7, warm=0, h=2, rho=0.4)
    for _ in range(100):
        assert 0 <= aec.update(0, 1) <= 1
    before = (aec.v, aec.m, aec.nt, aec.multiplier())
    aec.update(100, 0)
    assert before == (aec.v, aec.m, aec.nt, aec.multiplier())
    assert aec.multiplier() <= 0.7


@pytest.mark.parametrize(
    "kwargs",
    [
        {"hfast": 0},
        {"fast": 2},
        {"gmax": 2},
        {"soft": -1},
        {"rho": -1},
        {"width": 0},
        {"h": 0},
        {"k": -1},
        {"warm": 1.5},
        {"t_off": np.nan},
    ],
)
def test_invalid_parameters(kwargs):
    with pytest.raises(ValueError):
        AdaptiveEdgeControl(**kwargs)


@pytest.mark.parametrize(
    "r,gross", [(np.nan, 1), (np.inf, 1), (1e308, 1), (0, np.nan), (0, -1)]
)
def test_invalid_update(r, gross):
    aec = AdaptiveEdgeControl()
    with pytest.raises(ValueError):
        aec.update(r, gross)
    assert aec.history() == []
