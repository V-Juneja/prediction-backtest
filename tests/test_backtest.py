"""Offline accounting, timing, financing, risk caps and cost checks."""

from copy import deepcopy

import numpy as np
import pandas as pd
import pytest
from numpy.testing import assert_allclose

from pp.aec import AdaptiveEdgeControl
from pp.backtest import cost_sensitivity, max_drawdown, run_backtest, write_paper_log
from pp.clustering import cluster_contracts
from pp.config import load_config
from pp.data.build import build_snapshots
from pp.data.synthetic import make_synthetic
from pp.sizing import CostModel, all_in_cost_yes


@pytest.fixture
def cfg():
    config = load_config()
    config["sizing"].update(bankroll=1000, kelly_fraction=1, per_contract_cap=0.2,
                            cluster_cap=0.25)
    config["costs"]["max_stake_usd"] = 100
    return config


@pytest.fixture
def preds():
    start = pd.Timestamp("2024-01-01", tz="UTC")
    return pd.DataFrame({"contract_id": ["a", "b"], "snapshot_ts": [start, start],
                         "horizon_h": 24, "p": 0.9, "p_se": 0.0, "market_p": 0.5,
                         "outcome": 1, "resolved_ts": start + pd.Timedelta(days=3),
                         "cluster_id": ["a", "b"], "is_real_money": True})


def test_synthetic_flb_and_market_no_edge(cfg):
    # The final noiseless quote recovers the latent terminal Bernoulli probability.
    markets, prices = make_synthetic(n_contracts=400, seed=24, flb_slope=0.4, noise=0)
    frame = build_snapshots(markets, prices)
    terminal = prices.sort_values("ts").groupby("contract_id").price_yes.last()
    true_p = 1 / (1 + np.exp(-np.log(terminal / (1 - terminal)) / 0.4))
    frame["p"] = frame.contract_id.map(true_p)
    frame["p_se"] = 0.0
    frame["cluster_id"] = frame.contract_id
    # Explicitly opt the synthetic TEST ONLY into cash accounting.
    frame["is_real_money"] = True
    cfg["costs"].update(fee_rate=0, half_spread=0, slippage=0)
    assert run_backtest(frame, cfg, use_aec=False).total_pnl > 0
    frame["p"] = frame.market_p
    result = run_backtest(frame, cfg)
    assert result.total_pnl == result.n_bets == 0


def test_costs_accounting_liquidity_and_paper_log(preds, cfg, tmp_path):
    result = run_backtest(preds, cfg)
    c = all_in_cost_yes(0.5, CostModel(**{k: cfg["costs"][k] for k in
                                       ("fee_rate", "half_spread", "slippage")}))
    assert_allclose(result.trades.cost, c)
    assert_allclose(result.trades.stake, 100)
    assert_allclose(result.total_pnl, 200 * (1 / c - 1))
    assert_allclose(result.equity_curve.equity.iloc[-1], 1000 + result.total_pnl)
    assert_allclose(result.roi, result.total_pnl / 200)
    assert result.fraction_of_positive_months == 1
    assert_allclose(result.monthly_pnl.pnl.sum(), result.total_pnl)
    path = tmp_path / "paper.csv"
    write_paper_log(result, path)
    assert path.read_text().startswith("# paper simulation run_timestamp=")
    assert len(pd.read_csv(path, comment="#")) == 2


def test_aec_only_at_resolution(preds, cfg, monkeypatch):
    class FastAEC(AdaptiveEdgeControl):
        def __init__(self):
            super().__init__(warm=0, h=0.001)

    monkeypatch.setattr("pp.backtest.AdaptiveEdgeControl", FastAEC)
    start = preds.snapshot_ts.iloc[0]
    preds.loc[0, "outcome"] = 0
    preds.loc[1, "snapshot_ts"] = start + pd.Timedelta(days=1)
    result = run_backtest(preds, cfg)
    assert_allclose(result.trades.aec_mult, [1, 1])
    assert len(result.aec_history) == 1  # Simultaneous outcomes aggregated.
    assert result.aec_history.resolved_at.min() > result.trades.placed_at.max()
    # At the exact resolution timestamp, the earlier loss may affect sizing.
    preds.loc[1, "snapshot_ts"] = preds.loc[0, "resolved_ts"]
    preds.loc[1, "resolved_ts"] += pd.Timedelta(days=1)
    result = run_backtest(preds, cfg)
    assert result.aec_history.iloc[0].multiplier < 1
    if len(result.trades) == 2:
        assert result.trades.iloc[1].aec_mult < 1
    assert len(result.aec_history) == 2  # Shadow ledger updates even if AEC shuts off.


def test_cluster_caps_reserve_open_positions(preds, cfg):
    metadata = pd.DataFrame({"contract_id": ["a", "b"], "event_id": "shared",
                             "question": ["A?", "B?"], "category": "test",
                             "scheduled_close": preds.resolved_ts})
    clusters = cluster_contracts(metadata)
    preds["cluster_id"] = preds.contract_id.map(clusters)
    cfg["sizing"]["cluster_cap"] = 0.15
    result = run_backtest(preds, cfg)
    assert_allclose(result.trades.stake.sum(), 150)
    preds.loc[1, "snapshot_ts"] += pd.Timedelta(days=1)
    result = run_backtest(preds, cfg)
    assert_allclose(result.trades.stake, [100, 50])
    assert_allclose(run_backtest(preds, cfg, use_clusters=False).trades.stake.sum(), 200)


def test_max_drawdown_and_losing_equity(preds, cfg):
    assert max_drawdown([100, 120, 90, 110, 80, 130]) == 40
    assert max_drawdown([]) == 0
    preds["outcome"] = 0
    result = run_backtest(preds, cfg)
    assert result.max_drawdown == 200


def test_cost_sensitivity_winning_panel(preds, cfg):
    # Dynamic resizing/filtering can improve realized PnL by avoiding losing bets;
    # monotonicity is valid for this winning panel, not for arbitrary outcomes.
    table = cost_sensitivity(preds, cfg, use_aec=False)
    assert len(table) == 27
    joint = table.loc[(table.fee_rate_multiplier == table.half_spread_multiplier)
                      & (table.fee_rate_multiplier == table.slippage_multiplier)]
    assert (joint.total_pnl.diff().dropna() <= 0).all()
    assert list(joint.fee_rate_multiplier) == [0.5, 1, 2]
    assert cfg["costs"]["fee_rate"] == 0.01


def test_no_play_money_pnl_and_single_horizon(preds, cfg):
    preds.loc[0, "is_real_money"] = False
    duplicate = preds.iloc[[1]].copy()
    duplicate["horizon_h"] = 72
    result = run_backtest(pd.concat([preds, duplicate]), cfg)
    assert result.skipped_non_real_money == 1 and result.n_bets == 1
    preds["is_real_money"] = False
    assert run_backtest(preds, cfg).total_pnl == 0
    preds["horizon_h"] = 72
    assert run_backtest(preds, cfg).n_bets == 0


def test_cash_funding_and_no_repeated_contracts(preds, cfg):
    cfg["sizing"].update(per_contract_cap=1, cluster_cap=1)
    cfg["costs"]["max_stake_usd"] = 10000
    result = run_backtest(pd.concat([preds, preds]), cfg, use_clusters=False)
    assert result.n_bets == 2
    assert result.trades.stake.sum() <= 1000
    assert result.equity_curve.equity.min() >= 0


def test_shrinkage_and_reject_bad_rows(preds, cfg):
    preds["p_se"] = 1.0
    assert (run_backtest(preds, cfg).trades.stake.sum()
            < run_backtest(preds, cfg, use_shrinkage=False).trades.stake.sum())
    invalid = deepcopy(preds)
    invalid.loc[0, "resolved_ts"] = invalid.loc[0, "snapshot_ts"]
    with pytest.raises(ValueError, match="resolution after"):
        run_backtest(invalid, cfg)


def test_manifold_never_produces_cash_pnl(preds, cfg):
    preds["source"] = "manifold"
    result = run_backtest(preds, cfg)
    assert result.total_pnl == 0 and result.skipped_non_real_money == 2
