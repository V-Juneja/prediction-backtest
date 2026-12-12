import json

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from pp.harness import (
    AsOfView,
    HoldoutLocked,
    LookaheadError,
    assign_holdout,
    dev_frame,
    holdout_frame,
    lock_holdout,
    walk_forward_folds,
    walk_forward_predict,
)


@pytest.fixture
def snapshots():
    # 30 independent contracts per month; multiple horizons cross month boundaries.
    records = []
    for month in pd.date_range("2023-01-01", periods=14, freq="MS", tz="UTC"):
        for j in range(30):
            close = month + pd.Timedelta(days=j % 20 + 3)
            for horizon in (24, 168):
                records.append(
                    {
                        "contract_id": f"{month:%Y%m}-{j}",
                        "snapshot_ts": close - pd.Timedelta(hours=horizon),
                        "scheduled_close_ts": close,
                        "resolved_ts": close + pd.Timedelta(hours=1),
                        "horizon_h": horizon,
                        "outcome": float(j % 3 == 0),
                        "market_p": 0.2 + (j % 5) / 10,
                        "post_volume": 999,
                    }
                )
    return pd.DataFrame(records)


def test_holdout_contracts_frozen_and_single_use(snapshots, tmp_path):
    path = tmp_path / "HOLDOUT_LOCK.json"
    lock = lock_holdout(snapshots, path)
    initial = path.read_bytes()
    dev = dev_frame(snapshots, lock)
    with pytest.raises(HoldoutLocked):
        holdout_frame(snapshots, lock)
    assert not (tmp_path / "HOLDOUT_USED.json").exists()
    hold = holdout_frame(snapshots, lock, i_really_mean_it=True)
    assert set(dev.contract_id).isdisjoint(hold.contract_id)
    assert len(hold) + len(dev) == len(snapshots)
    assert set(hold.contract_id) == set(lock["holdout_contract_ids"])
    assert hold.scheduled_close_ts.ge(pd.Timestamp(lock["holdout_start"])).all()
    used = json.loads((tmp_path / "HOLDOUT_USED.json").read_text())
    assert "test_holdout_contracts_frozen_and_single_use" in used["caller"]
    assert used["used_at"]
    with pytest.raises(HoldoutLocked, match="already"):
        holdout_frame(snapshots, lock, i_really_mean_it=True)
    assert lock_holdout(snapshots.sample(frac=1), path, holdout_fraction=0.9) == lock
    assert path.read_bytes() == initial
    missing = snapshots[snapshots.contract_id != hold.contract_id.iloc[0]]
    with pytest.raises(ValueError, match="no longer contains"):
        lock_holdout(missing, path)
    modified = snapshots.copy()
    modified.loc[0, "market_p"] = 0.9
    with pytest.raises(ValueError, match="differs"):
        lock_holdout(modified, path)


def test_quantile_weights_contracts_equally(snapshots):
    start = assign_holdout(snapshots, 0.2)
    duplicated = pd.concat([snapshots, snapshots.iloc[:2].loc[np.repeat([0, 1], 500)]])
    assert assign_holdout(duplicated, 0.2) == start


def test_view_boundaries_copies_and_fold_order(snapshots):
    previous = None
    for start, end, indices in walk_forward_folds(snapshots, min_train_resolved=30):
        assert previous is None or previous <= start
        previous = end
        view = AsOfView(snapshots, start, end - start)
        history = view.history()
        assert (history.resolved_ts < start).all()
        assert (history.snapshot_ts < start).all()
        assert history.contract_id.nunique() >= 30
        rows = snapshots.loc[indices]
        assert rows.snapshot_ts.ge(start).all() and rows.snapshot_ts.lt(end).all()
        current = view.current(rows)
        assert not {"outcome", "resolved_ts", "post_volume"} & set(current)
        assert "post_volume" not in history
        current["market_p"] = 0
        assert snapshots.loc[indices, "market_p"].gt(0).all()
        bad = rows.iloc[:1].copy()
        bad["snapshot_ts"] = end
        with pytest.raises(LookaheadError):
            view.current(bad)
    # Equality at the label availability boundary must be excluded.
    view = AsOfView(snapshots, snapshots.resolved_ts.iloc[0])
    assert not view.history().resolved_ts.eq(view.as_of).any()


def test_training_threshold_counts_contracts(snapshots):
    folds = list(walk_forward_folds(snapshots, min_train_resolved=200))
    assert folds
    start = folds[0][0]
    assert AsOfView(snapshots, start).history().contract_id.nunique() >= 200


def test_runner_fresh_instances_and_rng(snapshots):
    instances = []

    class Forecaster:
        def __init__(self):
            self.fitted = False
            instances.append(self)

        def fit(self, history):
            assert not self.fitted
            self.fitted = True
            assert "outcome" in history

        def predict(self, current):
            assert self.fitted
            assert "outcome" not in current and "resolved_ts" not in current
            return np.random.random(len(current))

    np.random.seed(98)
    state = np.random.get_state()
    a = walk_forward_predict(Forecaster, snapshots, seed=42)
    after = np.random.get_state()
    np.testing.assert_array_equal(state[1], after[1])
    assert state[2:] == after[2:]
    assert len(instances) == a.fold.nunique()
    b = walk_forward_predict(Forecaster, snapshots, seed=42)
    assert_frame_equal(a, b)
    assert list(a) == ["contract_id", "snapshot_ts", "horizon_h", "p", "fold"]
