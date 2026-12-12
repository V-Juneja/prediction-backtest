"""Probability calibration with conservative small-sample identity fallbacks."""

from typing import Protocol, Self

import numpy as np
from numpy.typing import ArrayLike, NDArray
from sklearn.isotonic import IsotonicRegression

from pp.ensemble import LogOddsStacker, logit
from pp.scoring import EPS, _paired, clip_prob


class Calibrator(Protocol):
    """Common fit/predict interface for probability calibration."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> Self: ...

    def predict(self, p: ArrayLike) -> NDArray[np.float64]: ...


class IdentityCalibrator:
    """Preserve probabilities, with endpoint clipping for safe downstream logits."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> Self:
        """Validate observations; identity has no learned parameters."""
        _paired(p, y)
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        """Return clipped input probabilities."""
        return clip_prob(p)


class PlattCalibrator(IdentityCalibrator):
    """Fit a slope and unpenalized intercept on probability log odds."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> Self:
        """Fit only with at least 20 observations and both outcome classes."""
        values, labels = _paired(p, y)
        self.fallback_ = values.size < 20 or np.unique(labels).size < 2
        self.model_ = (
            None if self.fallback_ else LogOddsStacker(l2=1e-3).fit(logit(values)[:, None], labels)
        )
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        """Return calibrated probabilities or clipped identity on fallback."""
        if not hasattr(self, "model_"):
            raise ValueError("calibrator must be fitted before prediction")
        values = clip_prob(p)
        if self.fallback_:
            return values
        return self.model_.predict_proba(logit(values).reshape(-1, 1)).reshape(values.shape)


class IsotonicCalibrator(IdentityCalibrator):
    """Fit monotone isotonic probabilities, clipping out-of-range inputs."""

    def fit(self, p: ArrayLike, y: ArrayLike) -> Self:
        """Fit only with at least 20 observations and both outcome classes."""
        values, labels = _paired(p, y)
        self.fallback_ = values.size < 20 or np.unique(labels).size < 2
        self.model_ = (
            None
            if self.fallback_
            else IsotonicRegression(out_of_bounds="clip", y_min=EPS, y_max=1 - EPS).fit(
                values, labels
            )
        )
        return self

    def predict(self, p: ArrayLike) -> NDArray[np.float64]:
        """Return calibrated probabilities or clipped identity on fallback."""
        if not hasattr(self, "model_"):
            raise ValueError("calibrator must be fitted before prediction")
        values = clip_prob(p)
        if self.fallback_:
            return values
        return clip_prob(self.model_.predict(values.reshape(-1))).reshape(values.shape)


def make_calibrator(name: str) -> Calibrator:
    """Construct an identity, platt, or isotonic calibrator by name."""
    types = {
        "identity": IdentityCalibrator,
        "platt": PlattCalibrator,
        "isotonic": IsotonicCalibrator,
    }
    if name not in types:
        raise ValueError("unknown calibrator name")
    return types[name]()
