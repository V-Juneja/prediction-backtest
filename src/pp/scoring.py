"""Pure probability scoring, reliability summaries, and outcome-price de-vigging."""

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import brentq

EPS = 1e-6


def _prob_array(p: ArrayLike) -> NDArray[np.float64]:
    values = np.asarray(p, dtype=float)
    if not np.all(np.isfinite(values)) or np.any((values < 0) | (values > 1)):
        raise ValueError("probabilities must be finite and in [0, 1]")
    return values


def _paired(p: ArrayLike, y: ArrayLike) -> tuple[NDArray, NDArray]:
    values = _prob_array(p)
    labels = np.asarray(y, dtype=float)
    if values.ndim != 1 or values.size == 0 or labels.shape != values.shape:
        raise ValueError("p and y must be matching nonempty 1-D arrays")
    if not np.all((labels == 0) | (labels == 1)):
        raise ValueError("y must contain only binary labels")
    return values, labels


def clip_prob(p: ArrayLike, eps: float = EPS) -> NDArray[np.float64]:
    """Clip finite probabilities away from zero and one."""
    if not np.isfinite(eps) or not 0 < eps < 0.5:
        raise ValueError("eps must be in (0, 0.5)")
    return np.clip(_prob_array(p), eps, 1 - eps)


def log_loss_vec(p: ArrayLike, y: ArrayLike) -> NDArray[np.float64]:
    """Return per-observation binary cross-entropy in nats."""
    values, labels = _paired(p, y)
    values = clip_prob(values)
    return -(labels * np.log(values) + (1 - labels) * np.log1p(-values))


def log_loss(p: ArrayLike, y: ArrayLike) -> float:
    """Return mean clipped binary cross-entropy in nats."""
    return float(np.mean(log_loss_vec(p, y)))


def brier_vec(p: ArrayLike, y: ArrayLike) -> NDArray[np.float64]:
    """Return squared probability errors (without clipping perfect forecasts)."""
    values, labels = _paired(p, y)
    return (values - labels) ** 2


def brier(p: ArrayLike, y: ArrayLike) -> float:
    """Return mean squared probability error."""
    return float(np.mean(brier_vec(p, y)))


def reliability_table(
    p: ArrayLike, y: ArrayLike, n_bins: int = 10, strategy: str = "uniform"
) -> pd.DataFrame:
    """Summarize nonempty bins; ties in quantile edges are collapsed.

    Bins are left-closed/right-open, except the last includes its right edge.
    """
    values, labels = _paired(p, y)
    if isinstance(n_bins, bool) or not isinstance(n_bins, (int, np.integer)) or n_bins < 1:
        raise ValueError("n_bins must be a positive integer")
    if strategy == "uniform":
        edges = np.linspace(0, 1, n_bins + 1)
    elif strategy == "quantile":
        edges = np.unique(np.quantile(values, np.linspace(0, 1, n_bins + 1)))
        if edges.size == 1:
            edges = np.repeat(edges, 2)
    else:
        raise ValueError("strategy must be uniform or quantile")
    bins = np.clip(np.searchsorted(edges, values, side="right") - 1, 0, len(edges) - 2)
    rows = []
    for i in range(len(edges) - 1):
        mask = bins == i
        if np.any(mask):
            rows.append(
                (edges[i], edges[i + 1], values[mask].mean(), labels[mask].mean(), int(mask.sum()))
            )
    return pd.DataFrame(rows, columns=["bin_lo", "bin_hi", "mean_p", "freq", "count"])


def ece(p: ArrayLike, y: ArrayLike, n_bins: int = 10, strategy: str = "uniform") -> float:
    """Return count-weighted absolute calibration error over nonempty bins."""
    table = reliability_table(p, y, n_bins, strategy)
    return float(np.average(abs(table.mean_p - table.freq), weights=table["count"]))


def devig(prices: ArrayLike, method: str = "multiplicative") -> NDArray[np.float64]:
    """Normalize mutually exclusive outcome prices, including underround books.

    Power solves sum(price ** k) = 1. Shin solves the standard insider-fraction
    equation; underrounds use its negative-z extension (no insider interpretation).
    Zero-price outcomes retain zero probability. A unit price with other positive
    prices has no finite power solution and is rejected for that method.
    """
    values = _prob_array(prices)
    if values.ndim != 1 or not values.size or values.sum() <= 0:
        raise ValueError("prices must be a nonempty 1-D book with positive total")
    if method not in {"multiplicative", "power", "shin"}:
        raise ValueError("unknown de-vig method")
    total = values.sum()
    positive = values > 0
    active = values[positive]
    if method == "multiplicative" or active.size == 1 or abs(total - 1) < 1e-14:
        return values / total
    if method == "power":
        if np.any(active == 1):
            raise ValueError("power method requires prices below one in a multi-outcome book")
        hi = 1.0
        while np.sum(active**hi) > 1:
            hi *= 2
        k = brentq(lambda k: np.sum(active**k) - 1, 0, hi, xtol=1e-14)
        probs = active**k
    else:

        def shin(z: float) -> NDArray:
            a = active * (active / total)
            root = np.sqrt(z * z + 4 * (1 - z) * a)
            # Rationalize for positive z to avoid cancellation near z=1.
            return 2 * a / (root + z) if z >= 0 else (root - z) / (2 * (1 - z))

        lo = -1.0
        while shin(lo).sum() < 1:
            lo *= 2
        z = brentq(lambda z: shin(z).sum() - 1, lo, 1.0, xtol=1e-14)
        probs = shin(z)
    result = np.zeros_like(values)
    result[positive] = probs / probs.sum()
    return result


def devig_binary(
    yes_price: float, no_price: float | None = None, method: str = "multiplicative"
) -> float:
    """Return fair YES probability; a lone midpoint is already fair."""
    if np.ndim(yes_price) != 0 or (no_price is not None and np.ndim(no_price) != 0):
        raise ValueError("binary prices must be scalars")
    if method not in {"multiplicative", "power", "shin"}:
        raise ValueError("unknown de-vig method")
    if no_price is None:
        return float(clip_prob(yes_price))
    return float(devig([yes_price, no_price], method)[0])
