"""Logistic coefficient recovery and adaptive expert weighting."""

import numpy as np
import pytest

from pp.ensemble import HedgeWeights, LogOddsStacker, expit, logit


def test_link_roundtrip_and_extremes():
    np.testing.assert_allclose(expit(logit([0.1, 0.5, 0.9])), [0.1, 0.5, 0.9])
    assert np.isfinite(logit([0, 1])).all()
    assert np.all((expit([-np.inf, np.inf]) > 0) & (expit([-np.inf, np.inf]) < 1))


def test_stacker_coefficient_recovery():
    rng = np.random.default_rng(12)
    x = rng.normal(size=(60_000, 3))
    coef = np.array([1.1, -0.7, 0.4])
    y = rng.binomial(1, expit(x @ coef - 0.3))
    fit = LogOddsStacker().fit(x, y)
    np.testing.assert_allclose(fit.coef_, coef, atol=0.1)
    assert fit.intercept_ == pytest.approx(-0.3, abs=0.1)
    assert not fit.fallback_
    assert fit.predict_proba(x[:3]).shape == (3,)


@pytest.mark.parametrize("label", [0, 1])
def test_single_class_market_fallback(label):
    x = logit(np.array([[0.2, 0.8], [0.7, 0.4]]))
    fit = LogOddsStacker().fit(x, [label, label])
    assert fit.fallback_
    np.testing.assert_array_equal(fit.coef_, [1, 0])
    assert fit.intercept_ == 0
    np.testing.assert_allclose(fit.predict_proba(x), [0.2, 0.7])


def test_weighting_intercept_and_refit():
    x = np.zeros((100, 1))
    y = np.tile([0, 1], 50)
    fit = LogOddsStacker(l2=1e6).fit(x, y, sample_weight=np.tile([1, 3], 50))
    assert fit.intercept_ == pytest.approx(np.log(3), abs=1e-5)
    assert fit.coef_[0] == 0
    assert LogOddsStacker(fit_intercept=False).fit(x, y).intercept_ == 0
    fit.fit(x, np.ones(100))
    assert fit.fallback_
    fit.fit(x, y)
    assert not fit.fallback_
    assert LogOddsStacker().fit(x, y, sample_weight=y).fallback_


def test_hedge():
    hedge = HedgeWeights(2, eta=0.5)
    np.testing.assert_allclose(hedge.weights(), [0.5, 0.5])
    np.testing.assert_allclose(hedge.combine([[0.2, 0.8], [0, 1]]), [0.5, 0.5])
    for _ in range(1000):
        hedge.update([0.9, 0.1], 1)
    assert hedge.weights()[0] > 0.999
    assert hedge.weights().sum() == pytest.approx(1)
    np.testing.assert_allclose(hedge.combine([[0.9, 0.1]]), [0.9])
    hedge.weights()[0] = 0
    assert hedge.weights()[0] > 0.999


def test_zero_weight_rows_are_excluded():
    x = np.array([[-2.0], [-1.0], [1.0], [2.0]])
    y = np.array([0, 1, 0, 1])
    reference = LogOddsStacker().fit(x, y)
    augmented = LogOddsStacker().fit(
        np.vstack([x, [[1e308]]]), np.append(y, 0), sample_weight=[1, 1, 1, 1, 0]
    )
    np.testing.assert_allclose(augmented.coef_, reference.coef_)
    assert augmented.intercept_ == pytest.approx(reference.intercept_)


def test_empty_predictions_and_zero_learning_rate():
    fit = LogOddsStacker().fit([[0.0]], [1])
    assert fit.predict_proba(np.empty((0, 1))).shape == (0,)
    hedge = HedgeWeights(2, eta=0)
    hedge.update([0, 1], 1)
    np.testing.assert_allclose(hedge.weights(), [0.5, 0.5])
    assert hedge.combine(np.empty((0, 2))).shape == (0,)


@pytest.mark.parametrize(
    "x,y,w",
    [
        ([], [], None),
        ([[0]], [2], None),
        ([[np.nan]], [0], None),
        ([[0]], [0], [0]),
        ([[0]], [0], [-1]),
        ([[0]], [0], [1, 2]),
        ([[0]], [0], [np.nan]),
    ],
)
def test_stacker_invalid(x, y, w):
    with pytest.raises(ValueError):
        LogOddsStacker().fit(x, y, sample_weight=w)


def test_other_invalid():
    with pytest.raises(ValueError):
        LogOddsStacker(l2=-1)
    with pytest.raises(ValueError):
        LogOddsStacker().predict_proba([[0]])
    with pytest.raises(ValueError):
        LogOddsStacker().fit([[0]], [0]).predict_proba([[0, 0]])
    with pytest.raises(ValueError):
        expit([np.nan])
    with pytest.raises(ValueError):
        HedgeWeights(0)
    with pytest.raises(ValueError):
        HedgeWeights(2, eta=-0.1)
    with pytest.raises(ValueError):
        HedgeWeights(2).combine([[0.5]])
    with pytest.raises(ValueError):
        HedgeWeights(2).update([0.5, 0.5], 2)
    with pytest.raises(ValueError):
        HedgeWeights(2).update([0.5], 1)


def test_stacker_recovers_from_line_search_failure_using_analytic_hessian(monkeypatch):
    from scipy.optimize import OptimizeResult
    from scipy.optimize import minimize as real_minimize

    import pp.ensemble as module

    rng = np.random.default_rng(91)
    x = rng.normal(size=(200, 2))
    y = rng.binomial(1, expit(x[:, 0] - .5 * x[:, 1]))
    reference = LogOddsStacker().fit(x, y)
    methods = []

    def minimize(fun, initial, **kwargs):
        methods.append(kwargs['method'])
        if len(methods) == 1:
            return OptimizeResult(success=False, x=np.zeros_like(initial), message='line search')
        # Compare supplied Hessian with a finite-difference gradient derivative.
        eps = 1e-5
        numeric = np.column_stack([
            (fun(initial + eps * v)[1] - fun(initial - eps * v)[1]) / (2 * eps)
            for v in np.eye(len(initial))
        ])
        np.testing.assert_allclose(kwargs['hess'](initial), numeric, atol=1e-8)
        return real_minimize(fun, initial, **kwargs)

    monkeypatch.setattr(module, 'minimize', minimize)
    fit = LogOddsStacker().fit(x, y)
    assert methods == ['L-BFGS-B', 'trust-exact']
    np.testing.assert_allclose(fit.predict_proba(x), reference.predict_proba(x), atol=1e-6)


def test_stacker_does_not_accept_genuine_nonconvergence(monkeypatch):
    from scipy.optimize import OptimizeResult

    import pp.ensemble as module

    def failed(fun, initial, **kwargs):
        return OptimizeResult(success=False, x=np.zeros_like(initial), message='failed')

    monkeypatch.setattr(module, 'minimize', failed)
    with pytest.raises(ValueError, match='optimization failed'):
        LogOddsStacker().fit([[-2], [-1], [1], [2]], [0, 0, 1, 1])
