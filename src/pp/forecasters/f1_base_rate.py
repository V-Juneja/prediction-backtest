"""Cell-level Beta-Binomial shrinkage toward historical market probabilities."""

import numpy as np
import pandas as pd

from pp.ensemble import expit, logit
from pp.forecasters.base import register
from pp.scoring import clip_prob


@register("f1_base_rate")
class BaseRateForecaster:
    def __init__(self, prior_strength=20, pure=False):
        if not np.isfinite(prior_strength) or prior_strength <= 0:
            raise ValueError("prior_strength must be positive and finite")
        self.prior_strength = prior_strength
        self.pure = pure
        self.cells_ = {}

    @staticmethod
    def _keys(frame):
        return zip(
            frame.category.fillna("<missing>"),
            frame.price_band,
            np.select([frame.hours_to_close <= 24, frame.hours_to_close <= 72], [0, 1], 2),
        )

    def fit(self, history):
        self.cells_ = {}
        if history.empty:
            return self
        cells = pd.DataFrame({
            "key": list(self._keys(history)),
            "p": clip_prob(history.market_p),
            "y": history.outcome.to_numpy(dtype=float),
        })
        for key, group in cells.groupby("key", sort=False):
            mean = group.p.mean()
            freq = (group.y.sum() + self.prior_strength * mean) / (
                len(group) + self.prior_strength
            )
            self.cells_[key] = (float(clip_prob(freq)), float(clip_prob(mean)))
        return self

    def predict(self, current):
        p = clip_prob(current.market_p)
        result = p.copy()
        for i, key in enumerate(self._keys(current)):
            if key in self.cells_:
                freq, mean = self.cells_[key]
                result[i] = freq if self.pure else expit(logit(p[i]) + logit(freq) - logit(mean))
        return clip_prob(result)


@register("f1_pure")
def pure_base_rate():
    # Price selects a cell and its prior, so this is NOT literally price-free.
    model = BaseRateForecaster(pure=True)
    model.name = "f1_pure"
    return model
