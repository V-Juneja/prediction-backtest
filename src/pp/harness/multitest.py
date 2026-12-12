"""Family-wise (Holm) and false-discovery-rate (BH) adjusted p-values."""

import numpy as np


def _sorted(pvals):
    p = np.asarray(pvals, dtype=float)
    if p.ndim != 1 or not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
        raise ValueError("p-values must be a finite 1-D array in [0, 1]")
    order = np.argsort(p, kind="stable")
    return p, order


def holm(pvals):
    """Return step-down adjusted values in original hypothesis order."""
    p, order = _sorted(pvals)
    result = np.empty_like(p)
    result[order] = np.minimum(1, np.maximum.accumulate(p[order] * np.arange(len(p), 0, -1)))
    return result


def bh(pvals):
    """Return Benjamini-Hochberg step-up adjusted values in original order."""
    p, order = _sorted(pvals)
    result = np.empty_like(p)
    scaled = p[order] * len(p) / np.arange(1, len(p) + 1)
    result[order] = np.minimum(1, np.minimum.accumulate(scaled[::-1])[::-1])
    return result
