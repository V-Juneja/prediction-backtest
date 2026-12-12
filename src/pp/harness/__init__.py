"""Offline, time-safe evaluation primitives; final holdout access is single-use."""

from pp.harness.asof import AsOfView, LookaheadError
from pp.harness.bootstrap import block_ids, paired_block_bootstrap
from pp.harness.lookahead import assert_no_lookahead
from pp.harness.multitest import bh, holm
from pp.harness.runner import walk_forward_predict
from pp.harness.splits import (
    HoldoutLocked,
    assign_holdout,
    dev_frame,
    holdout_frame,
    lock_holdout,
    walk_forward_folds,
)

__all__ = [
    "AsOfView",
    "HoldoutLocked",
    "LookaheadError",
    "assert_no_lookahead",
    "assign_holdout",
    "bh",
    "block_ids",
    "dev_frame",
    "holdout_frame",
    "holm",
    "lock_holdout",
    "paired_block_bootstrap",
    "walk_forward_folds",
    "walk_forward_predict",
]
