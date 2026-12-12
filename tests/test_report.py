"""Development reporting consumes archived predictions, never holdout outcomes."""

import json
from pathlib import Path

import pandas as pd
import pytest

from pp.data.build import build_snapshots, write_derived
from pp.data.synthetic import make_synthetic
from pp.experiments import ExperimentRunner, _summary
from pp.harness.multitest import bh, holm
from pp.report import build_report

ABLATIONS = ("full_no_calibration", "full_hedge", "full_minus_f1_base_rate",
             "full_minus_h_flb", "full_minus_f7_consistency")


def test_report_tiny_synthetic_run(tmp_path):
    runner = ExperimentRunner(tmp_path, min_train_resolved=10, n_boot=19, trial_label="rerun")
    runner.specs_dir.mkdir(parents=True)
    for name in ("h_flb", "full_strategy", "f2_jev", "f3_local", *ABLATIONS):
        path = runner.specs_dir / f"{name}.toml"
        path.write_text((Path("experiments/specs") / path.name).read_text())
        runner.register(path)
    frame = build_snapshots(*make_synthetic(n_contracts=100, months=12, seed=15))
    write_derived(frame, "snapshots", root=runner.derived_dir,
                  manifest_root=tmp_path / "manifests", build_params={"source": "synthetic"})
    for name in ("h_flb", "full_strategy", "f2_jev", "f3_local", *ABLATIONS):
        trial = runner.run(name, "synthetic", "full")
        assert trial["status"] in {"ok", "blocked"}
        assert trial["label"] == "rerun"
    saved = pd.read_parquet(trial["predictions"])
    assert "p_se" in saved and (saved.p_se > 0).any()
    # A repeated full attempt must remain in the correction family even though
    # only its latest archive is displayed.
    runner.run("h_flb", "synthetic", "full")
    before = runner.trials_path.read_bytes()
    out = build_report("synthetic", root=tmp_path)
    for filename in ("REPORT.md", "benchmark.md", "benchmark.csv", "slices.csv", "ablations.csv",
                     "equity.png", "aec_effect.png", "monthly_pnl.csv", "cost_sensitivity.csv",
                     "paper_trades.csv", "three_way.csv", "calibration/h_flb.png",
                     "calibration/full_strategy.png", "calibration/f0_market.png"):
        assert (out / filename).stat().st_size > 0
    text = (out / "REPORT.md").read_text()
    assert "DEV walk-forward" in text
    assert "success stopping rule is therefore NOT met" in text
    assert "BLOCKED" in text
    assert not (tmp_path / "experiments/HOLDOUT_USED.json").exists()
    assert runner.trials_path.read_bytes() == before
    assert len(pd.read_csv(out / "cost_sensitivity.csv")) == 27
    trades = pd.read_csv(out / "paper_trades.csv", comment="#")
    assert trades.empty  # Synthetic is never promoted to real-money observations.
    ablations = pd.read_csv(out / "ablations.csv").set_index("ablation")
    assert ablations.loc[list(ABLATIONS), "status"].eq("DEV paired rows").all()
    assert (ablations.loc[list(ABLATIONS), "n"] > 0).all()
    assert ablations.loc["without_shrinkage", "status"].startswith("BLOCKED")
    benchmark = pd.read_csv(out / "benchmark.csv")
    row = benchmark.set_index("forecaster").loc["h_flb"]
    trials = [json.loads(line) for line in before.decode().splitlines()]
    assert row.log_loss == pytest.approx(trials[0]["metrics"]["log_loss"])
    full = [t for t in trials if t["stage"] == "full" and t["data"] == "synthetic"]
    pvals = [t["metrics"]["p_one_sided"] if t["status"] == "ok" else 1.0 for t in full]
    corrections = {t["trial_number"]: (hp, bq)
                   for t, hp, bq in zip(full, holm(pvals), bh(pvals))}
    by_number = {t["trial_number"]: t for t in full}
    ok = benchmark.loc[benchmark.stage.eq("full") & benchmark.status.eq("ok")]
    assert not ok.empty
    for row in ok.itertuples():
        metrics = by_number[row.trial_number]["metrics"]
        for column, metric in (("raw_p", "p_one_sided"), ("ci_lo", "ci_lo"),
                               ("ci_hi", "ci_hi"), ("mean_diff", "mean_diff"),
                               ("n", "n"), ("n_blocks", "n_blocks")):
            assert getattr(row, column) == pytest.approx(metrics[metric], abs=1e-12, rel=0)
        hp, bq = corrections[row.trial_number]
        assert row.holm_p == pytest.approx(hp, abs=1e-12, rel=0)
        assert row.bh_q == pytest.approx(bq, abs=1e-12, rel=0)
        assert row.n_boot == 19 and row.seed == runner.settings["seed"]
        assert row.metrics_source == "archived trial"
    assert pd.read_csv(out / "slices.csv").n_boot.eq(19).all()
    assert ablations.loc[list(ABLATIONS), "n_boot"].eq(19).all()
    assert "Statistical settings" in text
    archive = Path(trials[-1]["predictions"])  # Tamper the displayed repeated attempt.
    with archive.open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        build_report("synthetic", root=tmp_path)


@pytest.fixture
def archived_report(tmp_path, monkeypatch):
    """Small archive fixture; no external calls, fitting or holdout access."""
    import hashlib

    from pp.config import load_config

    frame = build_snapshots(*make_synthetic(n_contracts=12, months=3, seed=2))
    frame = frame.loc[frame.horizon_h.eq(24)].copy()
    frame["p"], frame["market_p"], frame["p_market"] = 0.6, 0.5, 0.5
    frame["p_se"], frame["outcome"] = 0.2, 1
    frame["is_real_money"], frame["source"] = True, "test_fixture"
    frame["cluster_id"] = frame.contract_id
    cfg = load_config()
    cfg["sizing"].update(bankroll=1000, per_contract_cap=1, cluster_cap=1, kelly_fraction=1)
    cfg["costs"]["max_stake_usd"] = 1000
    monkeypatch.setattr("pp.report.load_config", lambda: cfg)

    def report(jev_disjoint=False, missing_se=False, missing_clusters=False, mismatch=False,
               missing_settings=False, bad_metrics=False):
        trials = []
        for name in ("full_strategy", "h_flb", "f2_jev", "f3_local", *ABLATIONS):
            rows = frame.copy()
            if name == "f2_jev":
                rows["p"] = 0.55
            if missing_clusters:
                rows = rows.drop(columns="cluster_id")
                if name in ABLATIONS:
                    rows["p"] = 0.5 + 0.02 * (pd.RangeIndex(len(rows)) % 5)
            if name == "h_flb" and jev_disjoint:
                rows["contract_id"] = "disjoint:" + rows.contract_id
            if missing_se and name == "full_strategy":
                rows = rows.drop(columns="p_se")
            path = tmp_path / f"{name}.parquet"
            rows.to_parquet(path, index=False)
            n_boot = 19 if mismatch and name == "full_strategy" else 2000
            trials.append({"id": name, "stage": "screen", "status": "ok",
                           "trial_number": len(trials) + 1, "predictions": str(path),
                           "predictions_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                           "evaluation": {"min_train_resolved": 10,
                                          "n_boot": n_boot,
                                          "seed": 12345},
                           "metrics": _summary(rows, n_boot, 12345)})
        if missing_settings:
            del trials[0]["evaluation"]
        if bad_metrics:
            trials[0]["metrics"]["log_loss"] += 0.01
        monkeypatch.setattr(ExperimentRunner, "_adjusted", lambda self, data: (trials, []))
        return build_report("synthetic", root=tmp_path), frame, cfg
    return report


def test_ablation_bootstrap_preserves_archived_blocks(archived_report, tmp_path):
    from pp.experiments import KEYS
    from pp.harness.bootstrap import block_ids, paired_block_bootstrap
    from pp.scoring import log_loss_vec

    out, _, _ = archived_report(missing_clusters=True)
    full = pd.read_parquet(tmp_path / "full_strategy.parquet")
    assert "cluster_id" not in full
    table = pd.read_csv(out / "ablations.csv").set_index("ablation")
    for name in ABLATIONS:
        other = pd.read_parquet(tmp_path / f"{name}.parquet")
        aligned = full.merge(other[KEYS + ["p"]], on=KEYS,
                             suffixes=("", "_other"), validate="one_to_one")
        blocks = block_ids(aligned)
        fallback = aligned.assign(cluster_id=aligned.event_id.fillna(aligned.contract_id))
        assert blocks.nunique() < block_ids(fallback).nunique()
        expected = paired_block_bootstrap(
            log_loss_vec(aligned.p, aligned.outcome),
            log_loss_vec(aligned.p_other, aligned.outcome), blocks,
            n_boot=2000, seed=12345)
        for statistic, value in expected.items():
            assert table.loc[name, statistic] == pytest.approx(value)
    # Cash exposure accounting still receives its fallback clusters.
    assert not pd.read_csv(out / "paper_trades.csv", comment="#").empty


def test_available_and_disjoint_jev(archived_report):
    from pp.report import _comparison

    out, frame, _ = archived_report(jev_disjoint=True)
    table = pd.read_csv(out / "benchmark.csv").set_index("forecaster")
    f0 = table.loc["f0_market"]
    expected = _comparison(frame.assign(p=0.5), frame.p * 0 + 0.55,
                           n_boot=2000, seed=12345)
    assert f0.vs_jev == "DEV paired rows"
    assert f0.jev_n == len(frame)
    assert f0.jev_mean_diff == pytest.approx(expected["mean_diff"])
    assert f0.jev_ci_lo == pytest.approx(expected["ci_lo"])
    assert pd.notna(f0.jev_holm_p) and pd.notna(f0.jev_bh_q)
    assert table.loc["h_flb", "vs_jev"].startswith("BLOCKED")
    assert pd.isna(table.loc["h_flb", "jev_mean_diff"])
    assert pd.read_csv(out / "three_way.csv").status.eq("DEV common rows").all()


def test_report_costed_shrinkage_and_missing_inputs(archived_report):
    from pp.backtest import run_backtest

    out, frame, cfg = archived_report()
    ablations = pd.read_csv(out / "ablations.csv").set_index("ablation")
    full = run_backtest(frame, cfg)
    unshrunk = run_backtest(frame, cfg, use_shrinkage=False)
    assert full.trades.stake.sum() < unshrunk.trades.stake.sum()
    assert full.total_pnl == pytest.approx((full.trades.stake *
                                          (1 / full.trades.cost - 1)).sum())
    row = ablations.loc["without_shrinkage"]
    assert row.status == "DEV costed simulation"
    assert row.total_pnl == pytest.approx(unshrunk.total_pnl)
    assert row.pnl_diff_full_minus_ablation == pytest.approx(full.total_pnl - unshrunk.total_pnl)
    trades = pd.read_csv(out / "paper_trades.csv", comment="#")
    assert trades.pnl.sum() == pytest.approx(full.total_pnl)
    assert (trades.cost > 0.5).all()  # Positive fee, spread and slippage.
    out, _, _ = archived_report(missing_se=True)
    missing = pd.read_csv(out / "ablations.csv").set_index("ablation")
    assert missing.loc["without_shrinkage", "status"].startswith("BLOCKED")
    assert pd.isna(missing.loc["without_shrinkage"].get("total_pnl"))
    assert pd.read_csv(out / "cost_sensitivity.csv").total_pnl.isna().all()


def test_mismatched_evaluation_settings_are_blocked(archived_report):
    out, _, _ = archived_report(mismatch=True)
    benchmark = pd.read_csv(out / "benchmark.csv").set_index("forecaster")
    assert benchmark.loc["full_strategy", "vs_jev"] == "BLOCKED: mismatched evaluation settings"
    assert pd.isna(benchmark.loc["full_strategy", "jev_mean_diff"])
    ablations = pd.read_csv(out / "ablations.csv").set_index("ablation")
    assert ablations.loc[list(ABLATIONS), "status"].eq(
        "BLOCKED: mismatched evaluation settings").all()
    if "mean_diff" in ablations:
        assert ablations.loc[list(ABLATIONS), "mean_diff"].isna().all()
    three = pd.read_csv(out / "three_way.csv")
    assert three.status.eq("BLOCKED: mismatched evaluation settings").all()
    assert "mean_diff" not in three


def test_report_rejects_missing_settings_and_metric_mismatch(archived_report):
    with pytest.raises(ValueError, match="missing trial evaluation"):
        archived_report(missing_settings=True)
    with pytest.raises(ValueError, match="artifact/metric mismatch"):
        archived_report(bad_metrics=True)
