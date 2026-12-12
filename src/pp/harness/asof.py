"""Time-gated copies: the only dataframe interface exposed to forecasters."""

import pandas as pd


class LookaheadError(ValueError):
    """Information outside a forecast's admissible time window was used."""


class AsOfView:
    """Expose resolved history and label-free prediction rows, always as copies.

    The default prediction window is one calendar month. The runner supplies its
    exact fold length, including for non-monthly folds.
    """

    def __init__(self, snapshots, as_of, fold_length=None):
        self._snapshots = snapshots
        self.as_of = pd.Timestamp(as_of)
        self.fold_length = pd.DateOffset(months=1) if fold_length is None else fold_length
        if self.as_of + self.fold_length <= self.as_of:
            raise ValueError("fold_length must be positive")

    def history(self):
        frame = self._snapshots
        mask = (
            (frame.resolved_ts < self.as_of)
            & (frame.snapshot_ts < self.as_of)
            & frame.outcome.notna()
        )
        # post_ diagnostics are never model inputs, even in training.
        return frame.loc[mask, ~frame.columns.str.startswith("post_")].copy()

    def current(self, rows):
        if (
            rows.snapshot_ts.isna().any()
            or (rows.snapshot_ts >= self.as_of + self.fold_length).any()
        ):
            raise LookaheadError("current rows extend beyond the prediction fold")
        drop = [c for c in rows if c in {"outcome", "resolved_ts"} or c.startswith("post_")]
        return rows.drop(columns=drop).copy()
