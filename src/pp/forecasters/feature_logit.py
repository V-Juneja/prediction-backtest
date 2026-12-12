"""Shared hypothesis models; all transformations are fitted on history only."""

import numpy as np

from pp.calibration import IsotonicCalibrator
from pp.data.build import FEATURE_COLUMNS
from pp.ensemble import LogOddsStacker, logit
from pp.forecasters.base import register
from pp.scoring import clip_prob


class FeatureLogitForecaster:
    name = "feature_logit"

    def __init__(self, features: list[str], l2=1.0, calibrator=None, *, kind=None):
        unknown = set(features) - set(FEATURE_COLUMNS)
        if unknown:
            raise ValueError(f"features outside allow-list: {sorted(unknown)}")
        self.features = list(features)
        self.l2 = l2
        self.calibrator = calibrator
        self.kind = kind
        self.model_ = None
        self.categories_ = ()

    def _raw(self, frame):
        z = logit(frame.market_p)
        if self.kind == "drift":
            return (z * np.log1p(frame.hours_to_close.to_numpy(dtype=float)))[:, None]
        if self.kind == "attention":
            attention = np.log1p(frame.n_updates_7d.to_numpy(dtype=float))
            return np.column_stack([attention, z * attention])
        if self.kind == "category":
            return np.column_stack([frame.category.eq(c) for c in self.categories_]) if (
                self.categories_
            ) else np.empty((len(frame), 0))
        return frame[self.features].to_numpy(dtype=float)

    def _design(self, frame):
        raw = self._raw(frame)
        return np.column_stack([logit(frame.market_p), (raw - self.mean_) / self.std_])

    def fit(self, history):
        self.model_ = None
        self.categories_ = tuple(sorted(history.category.dropna().unique())) if (
            self.kind == "category"
        ) else ()
        raw = self._raw(history)
        if not np.isfinite(raw).all():
            raise ValueError("features must be finite")
        self.mean_ = raw.mean(axis=0) if len(history) else np.zeros(raw.shape[1])
        self.std_ = raw.std(axis=0) if len(history) else np.ones(raw.shape[1])
        self.std_ = np.where(self.std_ > 0, self.std_, 1.0)
        if not history.empty:
            if self.kind == "isotonic":
                self.calibrator.fit(history.market_p, history.outcome)
            else:
                self.model_ = LogOddsStacker(l2=self.l2).fit(
                    self._design(history), history.outcome
                )
                if self.calibrator is not None:
                    self.calibrator.fit(self.model_.predict_proba(self._design(history)),
                                        history.outcome)
        self.has_history_ = not history.empty
        return self

    def predict(self, current):
        if current.empty or not self.has_history_:
            return clip_prob(current.market_p)
        if self.kind == "isotonic":
            return self.calibrator.predict(current.market_p)
        p = self.model_.predict_proba(self._design(current))
        return clip_prob(p if self.calibrator is None else self.calibrator.predict(p))


def _factory(name, features, kind=None):
    @register(name)
    def factory():
        model = FeatureLogitForecaster(features, kind=kind)
        model.name = name
        return model


_factory("h_age", ["age_days", "age_logit"])
_factory("h_longshot_by_horizon", ["horizon_logit"])
_factory("h_staleness", ["price_age_hours", "staleness_logit"])
_factory("h_flb", [])
_factory("h_round", ["dist_round_10", "dist_round_25"])
_factory("h_drift", ["hours_to_close"], "drift")
_factory("h_meanrev", ["ret_24h", "abs_move_24h"])
_factory("h_momentum", ["ret_1h", "ret_7d"])
_factory("h_weekend", ["is_weekend"])
_factory("h_attention", ["n_updates_7d"], "attention")
_factory("h_vol", ["rv_7d"])
_factory("h_category", [], "category")


@register("h_flb_iso")
def isotonic_market():
    model = FeatureLogitForecaster([], calibrator=IsotonicCalibrator(), kind="isotonic")
    model.name = "h_flb_iso"
    return model
