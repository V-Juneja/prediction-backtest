"""Calibration improvement, monotonicity, and identity fallback coverage."""

import numpy as np
import pytest

from pp.calibration import (
    IdentityCalibrator,
    IsotonicCalibrator,
    PlattCalibrator,
    make_calibrator,
)
from pp.ensemble import expit, logit
from pp.scoring import clip_prob, ece


def test_platt_corrects_distortion_out_of_sample():
    rng = np.random.default_rng(31)
    p = expit(rng.normal(size=60_000) * 1.5)
    observed = expit(0.6 * logit(p))
    y = rng.binomial(1, p)
    model = PlattCalibrator().fit(observed[:30_000], y[:30_000])
    corrected = model.predict(observed[30_000:])
    assert ece(corrected, y[30_000:]) < ece(observed[30_000:], y[30_000:]) / 2


def test_isotonic_monotone_and_clips_out_of_training_range():
    p = np.linspace(0.2, 0.8, 100)
    model = IsotonicCalibrator().fit(p, np.arange(100) >= 50)
    predictions = model.predict(np.linspace(0, 1, 200))
    assert np.all(np.diff(predictions) >= 0)
    assert np.all((predictions > 0) & (predictions < 1))


@pytest.mark.parametrize("cls", [IdentityCalibrator, PlattCalibrator, IsotonicCalibrator])
@pytest.mark.parametrize("n,single", [(19, False), (30, True)])
def test_identity_fallbacks(cls, n, single):
    p = np.linspace(0, 1, n)
    y = np.ones(n) if single else np.arange(n) % 2
    model = cls().fit(p, y)
    np.testing.assert_array_equal(model.predict(p), clip_prob(p))
    np.testing.assert_array_equal(model.predict([0, 1]), clip_prob([0, 1]))


@pytest.mark.parametrize("cls", [PlattCalibrator, IsotonicCalibrator])
def test_refit_resets_learned_model(cls):
    model = cls().fit(np.linspace(0, 1, 30), np.arange(30) % 2)
    model.fit([0.1, 0.2], [0, 1])
    np.testing.assert_allclose(model.predict([0.3, 0.4]), [0.3, 0.4])


@pytest.mark.parametrize("name", ["identity", "platt", "isotonic"])
def test_factory_and_invalid(name):
    model = make_calibrator(name)
    for p, y in [([], []), ([0.5], [2]), ([np.nan], [1]), ([0.5], [1, 0])]:
        with pytest.raises(ValueError):
            model.fit(p, y)
    with pytest.raises(ValueError):
        model.predict([np.nan])


def test_invalid_factory_and_unfitted():
    with pytest.raises(ValueError):
        make_calibrator("missing")
    for cls in (PlattCalibrator, IsotonicCalibrator):
        with pytest.raises(ValueError):
            cls().predict([0.5])
