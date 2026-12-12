"""Fresh forecasters for each strictly chronological fold."""

import random

import numpy as np
import pandas as pd

from pp.forecasters.base import ForecasterUnavailable
from pp.forecasters.f3_local import contamination_flags
from pp.harness.asof import AsOfView
from pp.harness.splits import walk_forward_folds
from pp.llm.budget import BudgetExceeded


def walk_forward_predict(forecaster_factory, frame, *, freq="MS", min_train_resolved=200, seed=0):
    """Factories take no arguments; fit(history), predict(current) return probabilities.

    Seed Python/NumPy's legacy RNGs and restore caller RNG states on exit. Models
    using independent generators must set their own explicit deterministic seed.
    """
    np_state, py_state = np.random.get_state(), random.getstate()
    results = []
    try:
        np.random.seed(seed)
        random.seed(seed)
        for start, end, index in walk_forward_folds(frame, freq, min_train_resolved):
            view = AsOfView(frame, start, end - start)
            forecaster = forecaster_factory()
            forecaster.fit(view.history())
            rows = frame.loc[index]
            current = view.current(rows)
            se = None
            if hasattr(forecaster, "predict_with_se"):
                p, se = forecaster.predict_with_se(current)
                se = np.asarray(se, dtype=float)
                if se.shape != (len(rows),) or not np.isfinite(se).all() or (se < 0).any():
                    raise ValueError("predict_with_se must return finite nonnegative SE per row")
            else:
                p = forecaster.predict(current)
            p = np.asarray(p, dtype=float)
            if p.shape != (len(rows),) or not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
                raise ValueError("predict must return one finite probability per row")
            result = rows[["contract_id", "snapshot_ts", "horizon_h"]].copy()
            result["p"], result["fold"] = p, start
            if se is not None:
                result["p_se"] = se
            if getattr(forecaster, "requires_external", False):
                result["contaminated"] = contamination_flags(
                    rows, getattr(forecaster, "training_cutoff", None))
            results.append(result)
    except (ForecasterUnavailable, BudgetExceeded):
        blocked = pd.DataFrame(columns=["contract_id", "snapshot_ts", "horizon_h", "p", "fold"])
        blocked.attrs["status"] = "blocked"
        blocked.attrs["reason"] = "Forecaster unavailable; see docs/BLOCKED.md"
        return blocked
    finally:
        np.random.set_state(np_state)
        random.setstate(py_state)
    if not results:
        return pd.DataFrame(columns=["contract_id", "snapshot_ts", "horizon_h", "p", "fold"])
    return pd.concat(results, ignore_index=True)
