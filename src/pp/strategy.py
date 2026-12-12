"""History-only ensemble with disjoint, time-ordered stacking and calibration."""

import logging

import numpy as np
import pandas as pd

from pp.calibration import make_calibrator
from pp.ensemble import HedgeWeights, LogOddsStacker, logit
from pp.forecasters.base import REGISTRY, ForecasterUnavailable, register
from pp.llm.budget import BudgetExceeded

LOGGER = logging.getLogger(__name__)
DEFAULT_MEMBERS = ("f0_market", "f1_base_rate", "h_flb", "f7_consistency")


def _inputs(frame):
    return frame.drop(columns=[c for c in frame if c in {"outcome", "resolved_ts"}
                               or c.startswith("post_")]).copy()


@register("full_strategy")
class FullStrategyForecaster:
    """Fit experts, stacking, and calibration on successive history windows.

    Defaults are offline members only; external members can be supplied explicitly.
    With insufficient time-separated labels, retain the market and identity map.
    Bootstrap uncertainty is conditional on the fitted members and calibrator.
    """

    def __init__(self, members: list[str] | None = None, stacker_l2=1.0,
                 calibrator="platt", inner_val_months=3, *, hedge=False):
        self.members = list(dict.fromkeys(["f0_market", *(DEFAULT_MEMBERS if members is None
                                                       else members)]))
        if any(name not in REGISTRY or name.startswith("full_") for name in self.members):
            raise ValueError("members must be registered base forecasters")
        if not isinstance(inner_val_months, int) or inner_val_months < 1:
            raise ValueError("inner_val_months must be a positive integer")
        LogOddsStacker(l2=stacker_l2)  # Validate even when the short-history fallback applies.
        make_calibrator(calibrator)
        self.stacker_l2 = stacker_l2
        self.calibrator = calibrator
        self.inner_val_months = inner_val_months
        self.hedge = hedge

    def _blend_fit(self, probabilities, labels):
        if self.hedge:
            model = HedgeWeights(probabilities.shape[1])
            for row, label in zip(probabilities, labels):
                model.update(row, int(label))
            return model
        return LogOddsStacker(l2=self.stacker_l2).fit(logit(probabilities), labels)

    @staticmethod
    def _blend_predict(model, probabilities):
        if isinstance(model, HedgeWeights):
            return model.combine(probabilities)
        return model.predict_proba(logit(probabilities))

    def fit(self, history):
        history = history.sort_values("snapshot_ts", kind="stable").copy()
        self.dropped_members_ = {}
        self.models_ = {}
        self.stacker_ = None
        self.bootstrap_ = None
        self.calibrator_ = make_calibrator("identity")
        self.stack_rows_ = history.iloc[:0].copy()
        self.calibration_rows_ = history.iloc[:0].copy()
        if history.empty:
            inner_train, validation = history, history
        else:
            start = history.snapshot_ts.max() - pd.DateOffset(months=self.inner_val_months)
            inner_train = history.loc[(history.snapshot_ts < start) & (history.resolved_ts < start)]
            validation = history.loc[history.snapshot_ts >= start]
        predictions = []
        for name in self.members:
            try:
                member = REGISTRY[name]().fit(inner_train.copy())
                p = member.predict(_inputs(validation)) if len(validation) else np.empty(0)
                full_member = REGISTRY[name]().fit(history.copy())
            except (ForecasterUnavailable, BudgetExceeded) as exc:
                self.dropped_members_[name] = str(exc)
                LOGGER.warning("Dropped unavailable member %s: %s", name, exc)
                continue
            self.models_[name] = full_member
            predictions.append(p)
        self.member_names_ = list(self.models_)
        # The runner conservatively flags all rows when any active expert has
        # external pretraining. Do not silently certify an external ensemble.
        self.requires_external = any(getattr(REGISTRY[name], "requires_external", False)
                                     for name in self.member_names_)
        self.stack_p_ = np.empty((0, len(predictions)))
        self.stack_y_ = np.empty(0)
        times = validation.snapshot_ts.drop_duplicates().sort_values()
        if len(times) >= 2:
            cal_start = times.iloc[len(times) // 2]
            stack_mask = ((validation.snapshot_ts < cal_start)
                          & (validation.resolved_ts < cal_start)).to_numpy()
            cal_mask = (validation.snapshot_ts >= cal_start).to_numpy()
            self.stack_rows_ = validation.loc[stack_mask].copy()
            self.calibration_rows_ = validation.loc[cal_mask].copy()
            probabilities = np.column_stack(predictions)
            self.stack_p_ = probabilities[stack_mask]
            self.stack_y_ = validation.outcome.to_numpy()[stack_mask]
            if len(self.stack_y_):
                self.stacker_ = self._blend_fit(self.stack_p_, self.stack_y_)
                # Never refit the stacker on these calibrator-training rows.
                stacked = self._blend_predict(self.stacker_, probabilities[cal_mask])
                self.calibrator_ = make_calibrator(self.calibrator).fit(
                    stacked, validation.outcome.to_numpy()[cal_mask])
        return self

    def _probabilities(self, current):
        if not hasattr(self, "models_"):
            raise ValueError("strategy must be fitted before prediction")
        return np.column_stack([model.predict(_inputs(current))
                                for model in self.models_.values()])

    def predict(self, current):
        probabilities = self._probabilities(current)
        p = probabilities[:, 0] if self.stacker_ is None else self._blend_predict(
            self.stacker_, probabilities)
        return self.calibrator_.predict(p)

    def predict_with_se(self, current):
        """Return (probability, bootstrap SD) from 20 deterministic blend refits."""
        probabilities = self._probabilities(current)
        p = self.predict(current)
        if self.stacker_ is None:
            return p, np.zeros(len(current))
        if self.bootstrap_ is None:
            rng = np.random.default_rng(12345)
            self.bootstrap_ = []
            for _ in range(20):
                rows = rng.integers(0, len(self.stack_y_), len(self.stack_y_))
                self.bootstrap_.append(self._blend_fit(self.stack_p_[rows], self.stack_y_[rows]))
        draws = [self.calibrator_.predict(self._blend_predict(model, probabilities))
                 for model in self.bootstrap_]
        return p, np.std(draws, axis=0, ddof=1)


def _variant(name, **kwargs):
    @register(name)
    def factory():
        model = FullStrategyForecaster(**kwargs)
        model.name = name
        return model


_variant("full_no_calibration", calibrator="identity")
_variant("full_hedge", hedge=True)
for _member in DEFAULT_MEMBERS[1:]:
    _variant(f"full_minus_{_member}", members=[m for m in DEFAULT_MEMBERS if m != _member])
