"""Paired percentile bootstrap with whole dependence blocks resampled."""

import numpy as np
import pandas as pd


def paired_block_bootstrap(loss_a, loss_b, blocks, n_boot=2000, seed=0):
    """a-b < 0 favors a; aggregate all observations in sampled whole blocks."""
    a, b = np.asarray(loss_a, dtype=float), np.asarray(loss_b, dtype=float)
    keys = pd.Series(blocks)
    if (
        a.ndim != 1
        or not a.size
        or b.shape != a.shape
        or len(keys) != len(a)
        or not np.isfinite(a).all()
        or not np.isfinite(b).all()
        or keys.isna().any()
    ):
        raise ValueError("need aligned nonempty finite losses and nonmissing blocks")
    if isinstance(n_boot, bool) or not isinstance(n_boot, (int, np.integer)) or n_boot < 1:
        raise ValueError("n_boot must be a positive integer")
    codes, unique = pd.factorize(keys, sort=False)
    diff = a - b
    counts = np.bincount(codes)
    sums = np.bincount(codes, weights=diff)
    rng = np.random.default_rng(seed)
    means = np.empty(n_boot)
    for i in range(n_boot):
        sampled = rng.integers(0, len(unique), size=len(unique))
        means[i] = sums[sampled].sum() / counts[sampled].sum()
    lo, hi = np.quantile(means, [0.025, 0.975])
    return {
        "mean_diff": float(diff.mean()),
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "p_one_sided": float((1 + (means >= 0).sum()) / (1 + n_boot)),
        "n": len(a),
        "n_blocks": len(unique),
    }


def block_ids(frame, block="week"):
    """Use ISO scheduled-close week × cluster, keeping all horizons together.

    Scheduled close, rather than snapshot week, anchors multi-horizon contracts.
    Without close times use each contract's latest snapshot week. A contract's
    cluster must be stable. This is a week/cluster bootstrap, not an overlapping
    moving-block bootstrap; cross-week dependence requires a wider block design.
    """
    if block != "week":
        raise ValueError("only week blocks are supported")
    if frame.contract_id.isna().any():
        raise ValueError("contract IDs must be present")
    column = "scheduled_close_ts" if "scheduled_close_ts" in frame else "snapshot_ts"
    grouped = frame.groupby("contract_id")[column]
    if column == "scheduled_close_ts" and grouped.nunique(dropna=False).ne(1).any():
        raise ValueError("scheduled close must be stable per contract")
    anchor = pd.to_datetime(grouped.transform("max"), utc=True)
    if anchor.isna().any():
        raise ValueError("block timestamps must be present")
    iso = anchor.dt.isocalendar()
    week = iso.year.astype(str) + "-W" + iso.week.astype(str).str.zfill(2)
    if "cluster_id" in frame:
        if frame.groupby("contract_id").cluster_id.nunique(dropna=False).ne(1).any():
            raise ValueError("cluster must be stable per contract")
        cluster = frame.cluster_id
    else:
        cluster = pd.Series(None, index=frame.index, dtype=object)
    # JSON encoding prevents separators or missing cluster IDs from colliding.
    import json

    return pd.Series(
        [json.dumps([w, None if pd.isna(c) else str(c)]) for w, c in zip(week, cluster)],
        index=frame.index,
        name="block_id",
    )
