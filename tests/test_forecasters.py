import numpy as np
import pandas as pd
import pytest

from pp.data.build import build_snapshots
from pp.data.synthetic import make_synthetic
from pp.forecasters import REGISTRY
from pp.forecasters.f1_base_rate import BaseRateForecaster
from pp.forecasters.feature_logit import FeatureLogitForecaster
from pp.harness.bootstrap import block_ids, paired_block_bootstrap
from pp.harness.runner import walk_forward_predict
from pp.harness.splits import assign_holdout
from pp.scoring import log_loss_vec

EXPECTED = {
    "f0_market", "f1_base_rate", "f1_pure", "h_flb", "h_flb_iso", "h_round",
    "h_drift", "h_meanrev", "h_momentum", "h_weekend", "h_attention", "h_vol",
    "h_age", "h_longshot_by_horizon", "h_staleness",
    "h_category", "f7_consistency", "h_consistency",
    "full_strategy", "full_no_calibration", "full_hedge",
    "full_minus_f1_base_rate", "full_minus_h_flb", "full_minus_f7_consistency",
}


def test_registry_and_probabilities():
    assert set(REGISTRY) == EXPECTED | {"f2_jev", "f2_jev_with_price", "f3_local", "f4_nba"}
    frame = build_snapshots(*make_synthetic(50))
    current = frame.drop(columns=["outcome", "resolved_ts"])
    for name in EXPECTED:
        factory = REGISTRY[name]
        model = factory().fit(frame)
        assert isinstance(model.name, str)
        p = model.predict(current)
        assert p.shape == (len(frame),)
        assert np.all((p > 0) & (p < 1))
        assert model.predict(current.iloc[:0]).shape == (0,)
        empty = factory().fit(frame.iloc[:0])
        np.testing.assert_allclose(empty.predict(current), current.market_p)


@pytest.mark.parametrize("slope,noise", [(0.7, 0.3), (1.0, 0.0)])
def test_flb_walk_forward_and_efficient_market_guard(slope, noise):
    # Fixed engineering fixtures and parameters, never a research holdout trial.
    frame = build_snapshots(*make_synthetic(2000, seed=0, flb_slope=slope, noise=noise),
                            horizons_hours=[24])
    cutoff = assign_holdout(frame)
    dev = frame[frame.scheduled_close_ts < cutoff]
    prediction = walk_forward_predict(REGISTRY["h_flb"], dev)
    scored = prediction.merge(dev, on=["contract_id", "snapshot_ts", "horizon_h"],
                              validate="one_to_one")
    fitted_loss = log_loss_vec(scored.p, scored.outcome)
    market_loss = log_loss_vec(scored.market_p, scored.outcome)
    result = paired_block_bootstrap(fitted_loss, market_loss, block_ids(scored), seed=0)
    if slope == 0.7:
        assert result["mean_diff"] < 0, result
    else:
        assert result["ci_lo"] <= 0 <= result["ci_hi"], result


def test_base_rate_formula_and_empty_cells():
    history = pd.DataFrame({
        "category": ["a", "a"], "price_band": [3, 3], "hours_to_close": [24, 24],
        "market_p": [0.3, 0.4], "outcome": [1, 0],
    })
    model = BaseRateForecaster().fit(history)
    current = history.drop(columns="outcome").copy()
    current.category = "unseen"
    np.testing.assert_array_equal(model.predict(current), current.market_p)
    pure = REGISTRY["f1_pure"]().fit(history)
    freq = (1 + 20 * 0.35) / 22
    np.testing.assert_allclose(pure.predict(history), freq)
    from pp.ensemble import expit, logit
    np.testing.assert_allclose(model.predict(history),
                               expit(logit(history.market_p) + logit(freq) - logit(0.35)))


@pytest.mark.parametrize("feature", ["outcome", "post_volume", "resolved_ts", "unknown"])
def test_feature_allowlist(feature):
    with pytest.raises(ValueError, match="allow-list"):
        FeatureLogitForecaster([feature])


def test_history_only_standardization_and_categories():
    history = pd.DataFrame({
        "market_p": [0.2, 0.3, 0.7, 0.8], "outcome": [0, 1, 0, 1],
        "rv_7d": [1, 2, 3, 4], "category": ["a", "b", "a", "b"],
    })
    model = FeatureLogitForecaster(["rv_7d"]).fit(history)
    current = history.drop(columns="outcome").copy()
    current.rv_7d = 1e6
    model.predict(current)
    np.testing.assert_allclose(model.mean_, [2.5])
    np.testing.assert_allclose(model.std_, [np.std([1, 2, 3, 4])])
    categorical = REGISTRY["h_category"]().fit(history)
    current.category = "unseen"
    assert categorical.categories_ == ("a", "b")
    np.testing.assert_array_equal(categorical._raw(current), np.zeros((4, 2)))
