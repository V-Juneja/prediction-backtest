"""Every future registered forecaster must pass the same counterfactual audit."""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from pp.data.build import FEATURE_COLUMNS, build_snapshots
from pp.data.synthetic import make_synthetic
from pp.forecasters import REGISTRY
from pp.harness import LookaheadError, assert_no_lookahead


@pytest.fixture
def audit_frame():
    # Enough distinct resolved labels for the production 200-label threshold.
    close = pd.date_range("2022-01-01", periods=700, freq="D", tz="UTC")
    frame = pd.DataFrame(
        {
            "contract_id": [f"synthetic:{i}" for i in range(len(close))],
            "snapshot_ts": close - pd.Timedelta(days=1),
            "scheduled_close_ts": close,
            "resolved_ts": close + pd.Timedelta(hours=1),
            "horizon_h": 24,
            "outcome": np.zeros(len(close)),
            "market_p": np.linspace(0.2, 0.8, len(close)),
            "source": "synthetic",
            "category": "test",
            "event_id": None,
            "is_real_money": False,
        }
    )
    for column in FEATURE_COLUMNS:
        if column not in frame:
            frame[column] = 0.0
    frame["hours_to_close"] = 24.0
    frame["age_days"] = 10.0
    frame["is_weekend"] = frame.snapshot_ts.dt.day_of_week >= 5
    frame["price_band"] = (frame.market_p * 10).astype(int)
    return frame


class HonestForecaster:
    def fit(self, history):
        self.base_rate = history.outcome.mean()

    def predict(self, current):
        return (current.market_p.to_numpy(dtype=float) + self.base_rate) / 2


def test_honest_and_restoration(audit_frame):
    original = audit_frame.copy(deep=True)
    assert_no_lookahead(HonestForecaster, audit_frame)
    assert_frame_equal(audit_frame, original)


def test_test_catches_closure_leak(audit_frame):
    full_dataframe = audit_frame  # Deliberately bypasses the admissible history.

    class LeakyForecaster:
        def fit(self, history):
            self.p = full_dataframe.outcome.mean()

        def predict(self, current):
            return np.full(len(current), self.p)

    original = audit_frame.copy(deep=True)
    with pytest.raises(LookaheadError, match="affected rows"):
        assert_no_lookahead(LeakyForecaster, audit_frame)
    assert_frame_equal(audit_frame, original)


def test_future_feature_closure_leak(audit_frame):
    full_dataframe = audit_frame

    class LeakyFeatureForecaster:
        def fit(self, history):
            self.p = full_dataframe.market_p.iloc[-1]

        def predict(self, current):
            return np.full(len(current), self.p)

    with pytest.raises(LookaheadError):
        assert_no_lookahead(LeakyFeatureForecaster, audit_frame)


def test_nonvacuous_audit(audit_frame):
    with pytest.raises(ValueError, match="no eligible"):
        assert_no_lookahead(HonestForecaster, audit_frame.iloc[:5])
    with pytest.raises(ValueError, match="before"):
        assert_no_lookahead(HonestForecaster, audit_frame, cut=audit_frame.snapshot_ts.min())


@pytest.fixture(scope="module")
def synthetic_audit_frame():
    return build_snapshots(*make_synthetic(n_contracts=600))


@pytest.mark.parametrize("factory", [pytest.param(factory, id=name)
    for name, factory in REGISTRY.items() if not getattr(factory, "requires_external", False)])
def test_registered_forecaster_no_lookahead(factory, synthetic_audit_frame):
    assert_no_lookahead(factory, synthetic_audit_frame)


def test_feature_dtypes_do_not_change_past_model_inputs(audit_frame):
    class DtypeForecaster:
        def fit(self, history):
            self.count = len(history.select_dtypes(include="number").columns)

        def predict(self, current):
            return np.full(len(current), self.count / 100)

    assert_no_lookahead(DtypeForecaster, audit_frame)


def test_restores_frame_after_forecaster_failure(audit_frame):
    original = audit_frame.copy(deep=True)

    class FailingForecaster(HonestForecaster):
        def fit(self, history):
            if audit_frame.outcome.sum() > 0:
                raise RuntimeError("perturbed run failed")
            return super().fit(history)

    with pytest.raises(RuntimeError, match="perturbed run"):
        assert_no_lookahead(FailingForecaster, audit_frame)
    assert_frame_equal(audit_frame, original)
