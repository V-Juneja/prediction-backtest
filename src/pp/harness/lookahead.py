"""Counterfactual future perturbation audit, including closure-based cheating."""

import numpy as np
import pandas as pd

from pp.data.build import FEATURE_COLUMNS, METADATA_COLUMNS
from pp.harness.asof import LookaheadError
from pp.harness.runner import walk_forward_predict
from pp.harness.splits import walk_forward_folds


def assert_no_lookahead(factory, frame, cut=None, seed=0, *, freq="MS", min_train_resolved=200):
    """Earlier predictions must survive flipping future labels/features.

    The second run temporarily replaces columns on the *same* frame object so a
    deliberately cheating closure over it also sees the perturbation. Restore
    every column in finally, including on failure. This audit is synchronous;
    do not run it concurrently with other users of the same dataframe. It cannot
    detect hidden external data or a forecaster's private copy of future labels.
    """
    options = {"freq": freq, "min_train_resolved": min_train_resolved, "seed": seed}
    folds = list(walk_forward_folds(frame, freq, min_train_resolved))
    if not folds:
        raise ValueError("no eligible folds; leakage audit would be vacuous")
    if cut is None:
        cut = folds[len(folds) // 2][0]
    cut = pd.Timestamp(cut)
    before = walk_forward_predict(factory, frame, **options)
    earlier = before.snapshot_ts < cut
    if not earlier.any():
        raise ValueError("cut must leave some eligible predictions before it")
    altered = frame.copy(deep=True)
    future_labels = altered.resolved_ts >= cut
    altered.loc[future_labels, "outcome"] = 1 - altered.loc[future_labels, "outcome"]
    future_rows = altered.snapshot_ts >= cut
    if not future_labels.any() or not future_rows.any():
        raise ValueError("cut must leave future labels and features to perturb")
    rng = np.random.default_rng(seed)
    # Include custom features as well as the build allow-list; preserve split keys.
    features = [
        c
        for c in frame
        if c in FEATURE_COLUMNS
        or (c not in METADATA_COLUMNS and c != "cluster_id" and not c.startswith("post_"))
    ]
    for column in features:
        values = altered[column].copy()
        count = int(future_rows.sum())
        if pd.api.types.is_bool_dtype(values.dtype):
            noise = rng.integers(0, 2, count).astype(bool)
        elif pd.api.types.is_integer_dtype(values.dtype):
            noise = rng.integers(0, 10, count)
        elif pd.api.types.is_float_dtype(values.dtype):
            noise = rng.random(count)
        elif isinstance(values.dtype, pd.CategoricalDtype):
            noise = rng.choice(values.cat.categories, size=count)
        else:
            noise = np.array([f"noise:{x}" for x in rng.random(count)])
        values.loc[future_rows] = noise
        altered[column] = values
    changed = ["outcome", *features]
    original = {c: frame[c].copy(deep=True) for c in changed}
    try:
        for column in changed:
            frame[column] = altered[column]
        after = walk_forward_predict(factory, frame, **options)
    finally:
        for column, values in original.items():
            frame[column] = values
    keys = ["contract_id", "snapshot_ts", "horizon_h", "fold"]
    left, right = before.loc[earlier], after.loc[after.snapshot_ts < cut]
    if not left[keys].equals(right[keys]):
        raise LookaheadError("future perturbation changed the earlier prediction rows")
    equal = np.isclose(left.p.to_numpy(), right.p.to_numpy(), atol=1e-12, rtol=0)
    if not equal.all():
        raise LookaheadError(
            f"future information affected rows: {left.loc[~equal, keys].to_dict('records')}"
        )
