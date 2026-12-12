"""Deterministic, portable prediction exports for independent verification."""

import csv
import gzip
import io
from pathlib import Path

import pandas as pd

from pp.data.store import safe_component
from pp.harness.bootstrap import block_ids
from pp.report import _settings, verified_predictions

COLUMNS = ("forecaster", "trial_number", "stage", "n_boot", "seed", "contract_id",
           "snapshot_ts", "horizon_h", "block_id", "outcome", "p", "p_market")


def export_predictions(data_name, out_path=None, *, root="."):
    """Export exactly the successful archives selected by build_report."""
    safe_component(data_name)
    root = Path(root)
    default_dir = root / ("reports" if data_name == "synthetic" else "data/derived") / data_name
    out = Path(out_path) if out_path else default_dir / "preds_export.csv.gz"
    if data_name != "synthetic" and not out.resolve().is_relative_to(
        (root / "data/derived").resolve()
    ):
        raise ValueError("non-synthetic exports must be under data/derived/")
    selected, frames, _, _ = verified_predictions(data_name, root=root)
    parts = []
    for name, frame in frames.items():
        trial = selected[name]
        n_boot, seed = _settings(trial)
        part = frame[["contract_id", "snapshot_ts", "horizon_h", "outcome", "p",
                      "p_market"]].copy()
        part["block_id"] = block_ids(frame)
        part["forecaster"], part["trial_number"] = name, trial["trial_number"]
        part["stage"], part["n_boot"], part["seed"] = trial["stage"], n_boot, seed
        part["snapshot_ts"] = pd.to_datetime(part.snapshot_ts, utc=True)
        parts.append(part)
    combined = pd.concat(parts).sort_values(
        ["forecaster", "contract_id", "snapshot_ts", "horizon_h"])
    out.parent.mkdir(parents=True, exist_ok=True)
    with (out.open("wb") as raw,
          gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz,
          io.TextIOWrapper(gz, encoding="utf-8", newline="") as stream):
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in combined[list(COLUMNS)].itertuples(index=False, name=None):
            writer.writerow([value.isoformat() if isinstance(value, pd.Timestamp) else
                             format(value, ".17g") if isinstance(value, float) else value
                             for value in row])
    return out
