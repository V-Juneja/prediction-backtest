"""Scoring and de-vig identities, calibration sampling, and invalid inputs."""

import numpy as np
import pytest

from pp.scoring import (
    EPS,
    brier,
    brier_vec,
    clip_prob,
    devig,
    devig_binary,
    ece,
    log_loss,
    log_loss_vec,
    reliability_table,
)


def test_scores_and_endpoints():
    assert log_loss([0.5, 0.5], [0, 1]) == pytest.approx(np.log(2))
    assert brier([0, 1], [0, 1]) == 0
    np.testing.assert_array_equal(brier_vec([0, 1], [1, 0]), [1, 1])
    np.testing.assert_allclose(clip_prob([0, 1]), [EPS, 1 - EPS])
    assert np.isfinite(log_loss_vec([0, 1], [1, 0])).all()


@pytest.mark.parametrize("strategy", ["uniform", "quantile"])
def test_calibrated_draws(strategy):
    rng = np.random.default_rng(42)
    p = rng.uniform(size=200_000)
    y = rng.binomial(1, p)
    assert ece(p, y, strategy=strategy) < 0.01
    table = reliability_table(p, y, strategy=strategy)
    assert table["count"].sum() == len(p)
    assert (table["count"] > 0).all()
    assert list(table.columns) == ["bin_lo", "bin_hi", "mean_p", "freq", "count"]


def test_tied_bins_and_endpoints():
    table = reliability_table([0.5] * 30, [0, 1] * 15, strategy="quantile")
    assert len(table) == 1 and table["count"].iloc[0] == 30
    assert ece([0.5] * 30, [0, 1] * 15, strategy="quantile") == 0
    assert reliability_table([0, 1], [0, 1])["count"].sum() == 2


@pytest.mark.parametrize("method", ["multiplicative", "power", "shin"])
@pytest.mark.parametrize("prices", [[0.8, 0.3], [0.4, 0.2], [0.4, 0.4, 0.3], [0, 0.3, 0.4], [0, 1]])
def test_devig_books(method, prices):
    p = devig(prices, method)
    assert p.sum() == pytest.approx(1)
    assert np.all((p >= 0) & (p <= 1))
    assert p[np.array(prices) == 0].sum() == 0


def test_shin_unit_prices_and_tiny_underround():
    np.testing.assert_allclose(devig([1, 1], "shin"), [0.5, 0.5])
    np.testing.assert_allclose(devig([1, 1, 1], "shin"), [1 / 3] * 3)
    np.testing.assert_allclose(devig([1e-200, 1e-200], "shin"), [0.5, 0.5])


def test_devig_favorite_longshot_and_shin_binary():
    for method in ("power", "shin"):
        assert devig([0.8, 0.3], method)[1] < devig([0.8, 0.3])[1]
    np.testing.assert_allclose(devig([0.8, 0.3], "shin"), [0.75, 0.25])
    np.testing.assert_allclose(devig([0.8, 0.3]), [0.8 / 1.1, 0.3 / 1.1])
    assert devig_binary(0.6) == 0.6
    assert devig_binary(0) == EPS
    assert devig_binary(1) == 1 - EPS
    assert devig_binary(0.8, 0.3) == pytest.approx(0.8 / 1.1)


@pytest.mark.parametrize(
    "p,y",
    [
        ([], []),
        ([0.2], [0, 1]),
        ([[0.5]], [[1]]),
        ([np.nan], [1]),
        ([np.inf], [1]),
        ([1.1], [1]),
        ([0.2], [0.5]),
        ([0.2], [np.nan]),
    ],
)
@pytest.mark.parametrize("score", [log_loss, brier, ece, reliability_table])
def test_invalid_pairs(p, y, score):
    with pytest.raises(ValueError):
        score(p, y)


@pytest.mark.parametrize(
    "prices,method",
    [
        ([], "power"),
        ([0, 0], "shin"),
        ([[0.2, 0.4]], "power"),
        ([np.nan], "shin"),
        ([1, 0.2], "power"),
        ([0.2, 0.4], "unknown"),
    ],
)
def test_invalid_devig(prices, method):
    with pytest.raises(ValueError):
        devig(prices, method)


@pytest.mark.parametrize("kwargs", [{"n_bins": 0}, {"n_bins": 1.5}, {"strategy": "wrong"}])
def test_invalid_bins(kwargs):
    with pytest.raises(ValueError):
        ece([0.5], [1], **kwargs)


def test_invalid_clip_and_binary():
    with pytest.raises(ValueError):
        clip_prob([0.5], eps=0.5)
    with pytest.raises(ValueError):
        devig_binary([0.5])
    with pytest.raises(ValueError):
        devig_binary(0.5, method="bad")
