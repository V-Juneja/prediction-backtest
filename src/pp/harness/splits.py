"""Contract-level frozen holdout and chronological development folds."""

import hashlib
import inspect
import json
from pathlib import Path

import pandas as pd

from pp.harness.asof import AsOfView


class HoldoutLocked(RuntimeError):
    """The final holdout requires explicit, single-use access."""


def _contracts(snapshots):
    if snapshots.empty or snapshots.contract_id.isna().any():
        raise ValueError("need nonempty snapshots with contract IDs")
    grouped = snapshots.groupby("contract_id").scheduled_close_ts
    if snapshots.scheduled_close_ts.isna().any() or grouped.nunique().ne(1).any():
        raise ValueError("each contract needs exactly one scheduled close time")
    return grouped.first()


def assign_holdout(snapshots, holdout_fraction=0.2):
    """Return a close-time quantile across contracts, never across snapshot rows."""
    if not 0 < holdout_fraction < 1:
        raise ValueError("holdout_fraction must be in (0, 1)")
    return _contracts(snapshots).quantile(1 - holdout_fraction)


def _ids_hash(ids):
    return hashlib.sha256(json.dumps(sorted(ids), separators=(",", ":")).encode()).hexdigest()


def _dataset_hash(frame):
    """Use an attached manifest hash, or fingerprint an in-memory dataset.

    Parquet readers do not retain build manifests. Callers loading artifacts may
    attach sha256(manifest bytes) as frame.attrs['dataset_manifest_hash']; absent
    this, the lock records a canonical content fingerprint (synthetic tests too).
    """
    supplied = frame.attrs.get("dataset_manifest_hash")
    if supplied is not None:
        return str(supplied)
    columns = sorted(frame.columns)
    rows = pd.util.hash_pandas_object(frame[columns], index=False).to_numpy()
    return hashlib.sha256(
        json.dumps([(c, str(frame[c].dtype)) for c in columns]).encode()
        + rows[rows.argsort()].tobytes()
    ).hexdigest()


def _validate_lock(snapshots, lock):
    ids = lock["holdout_contract_ids"]
    if _ids_hash(ids) != lock["holdout_contract_ids_sha256"]:
        raise ValueError("holdout lock contract hash mismatch")
    if not set(ids).issubset(set(snapshots.contract_id)):
        raise ValueError("dataset no longer contains locked holdout contracts")
    if _dataset_hash(snapshots) != lock["dataset_manifest_hash"]:
        raise ValueError("dataset differs from the locked dataset")


def lock_holdout(snapshots, path="experiments/HOLDOUT_LOCK.json", holdout_fraction=0.2):
    """Create once with exclusive creation; existing locks are never recomputed."""
    path = Path(path)
    if not path.exists():
        start = assign_holdout(snapshots, holdout_fraction)
        closes = _contracts(snapshots)
        ids = sorted(closes.index[closes >= start].tolist())
        payload = {
            "holdout_start": start.isoformat(),
            "holdout_contract_ids": ids,
            "holdout_contract_ids_sha256": _ids_hash(ids),
            "dataset_manifest_hash": _dataset_hash(snapshots),
            "created_at": pd.Timestamp.now(tz="UTC").isoformat(),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x") as stream:
                stream.write(json.dumps(payload, sort_keys=True, indent=2) + "\n")
        except FileExistsError:
            pass  # Another caller won; use its frozen decision.
    lock = json.loads(path.read_text())
    _validate_lock(snapshots, lock)
    lock["_lock_path"] = str(path.resolve())
    return lock


def dev_frame(snapshots, lock):
    _validate_lock(snapshots, lock)
    return snapshots.loc[~snapshots.contract_id.isin(lock["holdout_contract_ids"])].copy()


def holdout_frame(snapshots, lock, i_really_mean_it=False):
    """Consume final evaluation access; even a failed evaluation uses the attempt."""
    if i_really_mean_it is not True:
        raise HoldoutLocked("explicit i_really_mean_it=True required")
    _validate_lock(snapshots, lock)
    used = Path(lock.get("_lock_path", "experiments/HOLDOUT_LOCK.json")).with_name(
        "HOLDOUT_USED.json"
    )
    caller = inspect.stack()[1]
    payload = {
        "used_at": pd.Timestamp.now(tz="UTC").isoformat(),
        "caller": f"{caller.filename}:{caller.lineno}:{caller.function}",
        "holdout_contract_ids_sha256": lock["holdout_contract_ids_sha256"],
    }
    try:
        with used.open("x") as stream:
            stream.write(json.dumps(payload, sort_keys=True, indent=2) + "\n")
    except FileExistsError as exc:
        raise HoldoutLocked("holdout has already been used") from exc
    return snapshots.loc[snapshots.contract_id.isin(lock["holdout_contract_ids"])].copy()


def walk_forward_folds(dev, freq="MS", min_train_resolved=200):
    """Yield chronological [start, end) test indices, counting distinct labels.

    Multiple horizons for one resolved contract count as one training label.
    Initial partial calendar periods are included when enough history exists.
    """
    if not dev.index.is_unique:
        raise ValueError("snapshot index must be unique")
    if min_train_resolved < 0:
        raise ValueError("min_train_resolved must be nonnegative")
    if dev.empty:
        return
    times = dev.snapshot_ts
    if times.isna().any():
        raise ValueError("snapshot timestamps must be present")
    offset = pd.tseries.frequencies.to_offset(freq)
    start = offset.rollback(times.min().normalize())
    if start + offset <= start:
        raise ValueError("fold frequency must advance time")
    while start <= times.max():
        end = start + offset
        test_index = dev.index[(times >= start) & (times < end)]
        history = AsOfView(dev, start, end - start).history()
        if len(test_index) and history.contract_id.nunique() >= min_train_resolved:
            yield start, end, test_index
        start = end
