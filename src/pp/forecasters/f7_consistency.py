"""Ex-ante cross-contract constraints on synchronized event snapshots.

Exclusive books require an explicit boolean `group_complete` plus either
`is_mutually_exclusive` or Polymarket's ex-ante `neg_risk` flag on EVERY row.
Adapters must also supply `group_expected_count`: the number of exhaustive
outcomes recorded ex ante, never a count inferred from surviving rows. Each
synchronized group must contain that many distinct, non-null contract IDs, with
the same count on every row. This survives snapshot/as-of filtering; incomplete
books remain unchanged. negRisk or event membership alone does not prove
completeness. No metadata is inferred from resolutions. Missing metadata disables
that constraint.

Thresholds and deadlines are matched only for identical normalized question
stems. Calendar parsing deliberately accepts explicit ISO dates only, avoiding
ambiguous years/time zones. Different timestamps in an hour are NOT pooled:
a later quote must never influence an earlier forecast. These are projections,
not evidence of an edge.

Intersecting threshold and deadline ladders are projected jointly with Dykstra's
algorithm onto the intersection of their isotonic constraint sets. Corrections
retain the least-squares objective relative to the original market probabilities.
"""

import re

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from pp.forecasters.base import register
from pp.forecasters.feature_logit import FeatureLogitForecaster
from pp.scoring import clip_prob, devig

_THRESHOLD = re.compile(
    r"(?:\babove\b|\bover\b|\bmore than\b|\bat least\b|>)\s*\$?"
    r"([\d,]+(?:\.\d+)?)\s*([kKmM%]?)(?!\w)", re.IGNORECASE
)
_DEADLINE = re.compile(r"\bby\s+(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)


def _parse(question, pattern):
    match = pattern.search(str(question))
    if match is None:
        return None
    stem = " ".join(pattern.sub("<value>", str(question)).lower().split())
    if pattern is _THRESHOLD:
        suffix = match[2].lower()
        value = float(match[1].replace(",", "")) * {"k": 1e3, "m": 1e6}.get(suffix, 1)
        # Percent and ordinary numerical quantities must never share a ladder.
        return stem + (" percent" if suffix == "%" else ""), value
    try:
        value = pd.Timestamp(match[1]).value
    except ValueError:
        return None
    return stem, value


def _true(group, column):
    if column not in group:
        return False
    # Do not interpret strings like 'False' or missing values as truthy flags.
    return group[column].map(lambda x: isinstance(x, (bool, np.bool_)) and bool(x)).all()


def _has_all_outcomes(group):
    if not {"group_expected_count", "contract_id"}.issubset(group):
        return False
    if group.contract_id.isna().any() or group.contract_id.duplicated().any():
        return False
    # Reject strings, booleans, nulls and fractional counts rather than coercing
    # ambiguous metadata. Floats are allowed for nullable/parquet numeric columns.
    return group.group_expected_count.map(
        lambda x: isinstance(x, (int, float, np.integer, np.floating))
        and not isinstance(x, (bool, np.bool_))
        and np.isfinite(x) and x == len(group)
    ).all()


def _joint_projection(probabilities, constraints):
    """Least-squares projection satisfying every ladder, including overlaps.

    Each constraint is (positions, numeric levels, increasing). Dykstra residuals
    distinguish this from simply overwriting or alternating independent fits.
    Fail closed if convergence cannot be established to numerical tolerance.
    """
    if not constraints:
        return probabilities.copy()
    projectors = [
        (positions, values, IsotonicRegression(increasing=increasing),
         np.zeros(len(positions)))
        for positions, values, increasing in constraints
    ]
    adjusted = probabilities.copy()
    for _ in range(10000):
        previous = adjusted.copy()
        for positions, values, model, residual in projectors:
            corrected = adjusted[positions] + residual
            projected = model.fit_transform(values, corrected)
            residual[:] = corrected - projected
            adjusted[positions] = projected
        # A stable cycle alone is insufficient: verify every constraint on
        # the final vector, after all other overlapping projections ran.
        if np.max(abs(adjusted - previous)) <= 1e-12 and all(
            np.max(abs(model.fit_transform(values, adjusted[positions])
                       - adjusted[positions])) <= 1e-12
            for positions, values, model, _ in projectors
        ):
            return adjusted
    raise RuntimeError("joint consistency projection did not converge")


@register("f7_consistency")
class ConsistencyForecaster:
    def fit(self, history):
        return self

    def _adjust(self, current):
        p = clip_prob(current.market_p)
        adjusted, incoherence = p.copy(), np.zeros(len(current))
        if not {"event_id", "snapshot_ts"}.issubset(current):
            return adjusted, incoherence
        rows = current.reset_index(drop=True).copy()
        rows["_hour"] = pd.to_datetime(rows.snapshot_ts, utc=True).dt.floor("h")
        for _, group in rows.groupby(["event_id", "_hour", "snapshot_ts"], sort=False):
            if len(group) < 2:
                continue
            if "contract_id" in group and group.contract_id.duplicated().any():
                continue  # Never count multiple observations of an outcome as a book.
            idx = group.index.to_numpy()
            if _true(group, "group_complete") and (
                _true(group, "is_mutually_exclusive") or _true(group, "neg_risk")
            ):
                if _has_all_outcomes(group):
                    adjusted[idx] = devig(p[idx])
                    incoherence[idx] = abs(p[idx].sum() - 1)
                continue  # Incomplete exclusive books must remain unchanged.
            if "question" not in group:
                continue
            constraints = []
            for pattern, increasing in ((_THRESHOLD, False), (_DEADLINE, True)):
                parsed = {}
                for i, question in group.question.items():
                    item = _parse(question, pattern)
                    if item is not None:
                        stem, value = item
                        parsed.setdefault(stem, []).append((i, value))
                for members in parsed.values():
                    if len(members) < 2 or len({value for _, value in members}) < 2:
                        continue
                    positions, values = zip(*members)
                    constraints.append((group.index.get_indexer(positions), values, increasing))
            adjusted[idx] = clip_prob(_joint_projection(p[idx], constraints))
            incoherence[idx] = abs(adjusted[idx] - p[idx])
        return clip_prob(adjusted), incoherence

    def predict(self, current):
        return self._adjust(current)[0]

    def incoherence_features(self, current):
        adjusted, incoherence = self._adjust(current)
        return pd.DataFrame({
            "incoherence_abs": incoherence,
            "adj_minus_market": adjusted - clip_prob(current.market_p),
        }, index=current.index)


@register("h_consistency")
class ConsistencyLogitForecaster(FeatureLogitForecaster):
    """Compute constraint features separately inside each supplied as-of frame.

    Derived features are private to this subclass, rather than weakening the
    public raw-feature allow-list to admit arbitrary precomputed columns.
    """

    def __init__(self):
        super().__init__([])

    def _raw(self, frame):
        return ConsistencyForecaster().incoherence_features(frame).to_numpy(dtype=float)
