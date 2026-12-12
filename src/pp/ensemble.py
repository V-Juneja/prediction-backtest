"""Log-odds stacking and numerically stable online expert weighting."""

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.optimize import minimize
from scipy.special import expit as _expit
from scipy.special import logsumexp

from pp.scoring import EPS, _paired, _prob_array, clip_prob, log_loss_vec


def logit(p: ArrayLike) -> NDArray[np.float64]:
    """Return finite log odds, clipping endpoint probabilities."""
    p = clip_prob(p)
    return np.log(p) - np.log1p(-p)


def expit(x: ArrayLike) -> NDArray[np.float64]:
    """Return sigmoid probabilities clipped to [EPS, 1-EPS]."""
    values = np.asarray(x, dtype=float)
    if np.any(np.isnan(values)):
        raise ValueError("log odds must not contain NaN")
    return np.clip(_expit(values), EPS, 1 - EPS)


def _matrix(x: ArrayLike, n_columns: int | None = None) -> NDArray:
    values = np.asarray(x, dtype=float)
    if (
        values.ndim != 2
        or values.shape[1] == 0
        or not np.all(np.isfinite(values))
        or (n_columns is not None and values.shape[1] != n_columns)
    ):
        raise ValueError("expected a finite (n, k) matrix with matching expert columns")
    return values


class LogOddsStacker:
    """Minimize weighted mean logistic loss plus l2*||coef||²/(2*sum(weights)).

    The intercept is never penalized. The first column is the market forecaster
    and is used unchanged when training labels contain only one class.
    """

    def __init__(self, l2: float = 1.0, fit_intercept: bool = True) -> None:
        if not np.isfinite(l2) or l2 < 0 or not isinstance(fit_intercept, bool):
            raise ValueError("l2 must be nonnegative and fit_intercept must be bool")
        self.l2 = l2
        self.fit_intercept = fit_intercept

    def fit(
        self, X_logit: ArrayLike, y: ArrayLike, sample_weight: ArrayLike | None = None
    ) -> "LogOddsStacker":
        """Fit coefficients using past observations supplied by the caller."""
        x = _matrix(X_logit)
        _, labels = _paired(np.zeros(x.shape[0]), y)
        w = np.ones(x.shape[0]) if sample_weight is None else np.asarray(sample_weight, dtype=float)
        if (
            w.shape != labels.shape
            or not np.all(np.isfinite(w))
            or np.any(w < 0)
            or w.sum() <= 0
            or not np.isfinite(w.sum())
        ):
            raise ValueError("sample weights must be finite, nonnegative, with positive total")
        # Zero-weight rows must not affect optimization, even through overflow in
        # their logits (0 * inf is NaN, rather than zero).
        included = w > 0
        x, labels, w = x[included], labels[included], w[included]
        self.fallback_ = np.unique(labels).size == 1
        if self.fallback_:
            self.coef_ = np.zeros(x.shape[1])
            self.coef_[0] = 1.0
            self.intercept_ = 0.0
            return self
        design = np.column_stack([x, np.ones(x.shape[0])]) if self.fit_intercept else x

        def objective(theta: NDArray) -> tuple[float, NDArray]:
            score = design @ theta
            penalty = theta.copy()
            if self.fit_intercept:
                penalty[-1] = 0
            loss = (
                np.dot(w, np.logaddexp(0, score) - labels * score)
                + self.l2 / 2 * np.dot(penalty, penalty)
            ) / w.sum()
            gradient = (design.T @ (w * (_expit(score) - labels)) + self.l2 * penalty) / w.sum()
            return float(loss), gradient

        result = minimize(
            objective,
            np.zeros(design.shape[1]),
            jac=True,
            method="L-BFGS-B",
            options={"gtol": 1e-9, "ftol": 1e-12, "maxiter": 2000, "maxls": 100},
        )
        def stationary(candidate, tolerance=1e-8):
            if not np.isfinite(candidate.x).all():
                return False
            loss, gradient = objective(candidate.x)
            return np.isfinite(loss) and np.isfinite(gradient).all() and (
                np.linalg.norm(gradient, ord=np.inf) <= tolerance
            )

        # BLAS/platform rounding can exhaust a line search near the optimum.
        # Re-solve the same convex objective with its analytic Hessian rather
        # than treating a solver status as evidence of successful fitting.
        if not result.success and not stationary(result):
            regularizer = np.ones(design.shape[1])
            if self.fit_intercept:
                regularizer[-1] = 0

            def hessian(theta):
                probabilities = _expit(design @ theta)
                curvature = w * probabilities * (1 - probabilities)
                return (design.T @ (curvature[:, None] * design)
                        + self.l2 * np.diag(regularizer)) / w.sum()

            start = result.x if np.isfinite(result.x).all() else np.zeros(design.shape[1])
            result = minimize(objective, start, jac=True, hess=hessian,
                              method="trust-exact", options={"gtol": 1e-9, "maxiter": 2000})
        if not result.success and not stationary(result):
            raise ValueError(f"stacker optimization failed: {result.message}")
        self.coef_ = result.x[: x.shape[1]].copy()
        self.intercept_ = float(result.x[-1]) if self.fit_intercept else 0.0
        return self

    def predict_proba(self, X_logit: ArrayLike) -> NDArray[np.float64]:
        """Return one positive-class probability per row."""
        if not hasattr(self, "coef_"):
            raise ValueError("stacker must be fitted before prediction")
        x = _matrix(X_logit, self.coef_.size)
        return expit(x @ self.coef_ + self.intercept_)


class HedgeWeights:
    """Online multiplicative weights, stored in log space to avoid underflow."""

    def __init__(self, n_experts: int, eta: float = 0.1) -> None:
        if (
            isinstance(n_experts, bool)
            or not isinstance(n_experts, (int, np.integer))
            or n_experts < 1
            or not np.isfinite(eta)
            or eta < 0
        ):
            raise ValueError("need positive integer n_experts and nonnegative finite eta")
        self.n_experts = n_experts
        self.eta = eta
        self._log_weights = np.full(n_experts, -np.log(n_experts))

    def weights(self) -> NDArray[np.float64]:
        """Return a fresh normalized weight vector."""
        return np.exp(self._log_weights)

    def combine(self, P: ArrayLike) -> NDArray[np.float64]:
        """Combine a probability matrix via its weighted log odds."""
        values = _prob_array(_matrix(P, self.n_experts))
        return expit(logit(values) @ self.weights())

    def update(self, p_row: ArrayLike, y: int) -> None:
        """Update after an outcome is observed, using each expert's log loss."""
        values = _prob_array(p_row)
        if values.shape != (self.n_experts,) or y not in (0, 1):
            raise ValueError("need one probability per expert and a binary outcome")
        loss = log_loss_vec(values, np.full(self.n_experts, y))
        updated = self._log_weights - self.eta * loss
        self._log_weights = updated - logsumexp(updated)
