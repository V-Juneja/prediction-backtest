import numpy as np
import pytest

from pp.harness import bh, holm


def test_hand_computed_examples():
    p = [0.01, 0.04, 0.03, 0.005]
    np.testing.assert_allclose(holm(p), [0.03, 0.06, 0.06, 0.02])
    np.testing.assert_allclose(bh(p), [0.02, 0.04, 0.04, 0.02])


@pytest.mark.parametrize("method", [holm, bh])
def test_monotone_capped_empty_ties_and_invalid(method):
    p = np.sort(np.r_[np.random.default_rng(0).random(100), [0, 0.01, 0.01, 1]])
    adjusted = method(p)
    assert np.all(np.diff(adjusted) >= 0)
    assert np.all((adjusted >= p) & (adjusted <= 1))
    assert method([]).size == 0
    np.testing.assert_allclose(method([1, 1]), [1, 1])
    for bad in ([np.nan], [-0.1], [1.1], [[0.1]]):
        with pytest.raises(ValueError):
            method(bad)
