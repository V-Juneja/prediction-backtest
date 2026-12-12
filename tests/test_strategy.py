"""Audits of the three disjoint history windows and ensemble fallbacks."""

import numpy as np
import pandas as pd
import pytest
from numpy.testing import assert_allclose

from pp.forecasters import REGISTRY, ForecasterUnavailable
from pp.strategy import DEFAULT_MEMBERS, FullStrategyForecaster


@pytest.fixture
def history():
    times = pd.date_range("2023-01-01", periods=240, freq="D", tz="UTC")
    return pd.DataFrame({"contract_id": [str(i) for i in range(len(times))],
                         "snapshot_ts": times, "resolved_ts": times + pd.Timedelta(hours=12),
                         "outcome": np.arange(len(times)) % 2,
                         "market_p": np.linspace(0.2, 0.8, len(times))})


def test_disjoint_time_windows_and_resolution_embargo(history, monkeypatch):
    fit_frames, predict_frames = [], []

    class Spy:
        def fit(self, frame):
            fit_frames.append(frame.copy())
            return self

        def predict(self, frame):
            predict_frames.append(frame.copy())
            assert "outcome" not in frame and "resolved_ts" not in frame
            return frame.market_p.to_numpy()

    monkeypatch.setitem(REGISTRY, "spy", Spy)
    # An older snapshot whose label arrives in the calibration window is embargoed.
    history.loc[170, "resolved_ts"] = history.snapshot_ts.iloc[-1]
    model = FullStrategyForecaster(["spy"]).fit(history)
    older, full = fit_frames
    val = predict_frames[0]
    assert older.resolved_ts.max() < val.snapshot_ts.min()
    assert older.snapshot_ts.max() < val.snapshot_ts.min()
    assert len(full) == len(history)
    stack, calibration = model.stack_rows_, model.calibration_rows_
    assert set(stack.contract_id).isdisjoint(calibration.contract_id)
    assert stack.resolved_ts.max() < calibration.snapshot_ts.min()
    assert "170" not in set(stack.contract_id)
    assert model.calibrator_.model_ is not None
    current = history.iloc[-4:].drop(columns=["outcome", "resolved_ts"])
    p, se = model.predict_with_se(current)
    assert len(model.bootstrap_) == 20
    assert np.isfinite(p).all() and np.isfinite(se).all() and (se >= 0).all()
    assert_allclose(p, model.predict(current))
    assert_allclose(se, model.predict_with_se(current)[1])


def test_unavailable_dropped_and_logged(history, monkeypatch, caplog):
    class Missing:
        def fit(self, frame):
            raise ForecasterUnavailable("offline unavailable")

    monkeypatch.setitem(REGISTRY, "missing", Missing)
    model = FullStrategyForecaster(["missing"]).fit(history)
    assert model.member_names_ == ["f0_market"]
    assert "missing" in model.dropped_members_
    assert "Dropped unavailable member missing" in caplog.text


def test_empty_and_short_history_fallback(history):
    for frame in (history.iloc[:0], history.iloc[:1]):
        model = FullStrategyForecaster(["f0_market"]).fit(frame)
        p, se = model.predict_with_se(history.iloc[:3])
        assert_allclose(p, history.market_p.iloc[:3])
        assert_allclose(se, 0)
    assert FullStrategyForecaster(["f0_market"]).fit(history).predict(history.iloc[:0]).size == 0


def test_ablation_factories():
    for member in DEFAULT_MEMBERS[1:]:
        model = REGISTRY[f"full_minus_{member}"]()
        assert member not in model.members and "f0_market" in model.members
    assert REGISTRY["full_no_calibration"]().calibrator == "identity"
    assert REGISTRY["full_hedge"]().hedge


def test_calibration_labels_never_train_stacker(history):
    first = FullStrategyForecaster(["f0_market"]).fit(history)
    changed = history.copy()
    late = first.calibration_rows_.index
    changed.loc[late, "outcome"] = 1 - changed.loc[late, "outcome"]
    second = FullStrategyForecaster(["f0_market"]).fit(changed)
    assert_allclose(first.stacker_.coef_, second.stacker_.coef_)
    assert_allclose(first.stacker_.intercept_, second.stacker_.intercept_)
