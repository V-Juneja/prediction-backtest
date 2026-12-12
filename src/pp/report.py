"""Artifact-only development reporting; never opens the locked holdout."""

import hashlib
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from pp.backtest import cost_sensitivity, run_backtest, write_paper_log
from pp.config import load_config
from pp.data.store import safe_component
from pp.experiments import KEYS, ExperimentRunner
from pp.harness.bootstrap import block_ids, paired_block_bootstrap
from pp.harness.multitest import bh, holm
from pp.scoring import brier, ece, log_loss_vec, reliability_table

SCOPE = "DEV walk-forward (holdout untouched)"
COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7"]


def _markdown(frame):
    """Small dependency-free Markdown table."""
    def cell(value):
        if pd.isna(value):
            return "—"
        if isinstance(value, float):
            return f"{value:.6f}"
        return str(value).replace("|", "\\|").replace("\n", " ")
    return "\n".join(["| " + " | ".join(frame.columns) + " |",
                      "| " + " | ".join(["---"] * len(frame.columns)) + " |"] +
                     ["| " + " | ".join(map(cell, row)) + " |"
                      for row in frame.itertuples(index=False, name=None)])


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def _settings(trial):
    """Require the bootstrap settings recorded with the prediction archive."""
    try:
        return trial["evaluation"]["n_boot"], trial["evaluation"]["seed"]
    except (KeyError, TypeError) as exc:
        raise ValueError("missing trial evaluation n_boot/seed") from exc


def _comparison(frame, other, *, n_boot, seed):
    return paired_block_bootstrap(log_loss_vec(frame.p, frame.outcome),
                                  log_loss_vec(other, frame.outcome), block_ids(frame),
                                  n_boot=n_boot, seed=seed)


def verified_predictions(data_name, *, root="."):
    """Select report trials and load hash-verified, unique prediction archives."""
    safe_component(data_name)
    root = Path(root)
    runner = ExperimentRunner(root)
    trials, full = runner._adjusted(data_name)
    selected = {}
    for trial in trials:
        name = trial["id"]
        if data_name != "synthetic":
            name = name.removesuffix("_" + data_name)
        old = selected.get(name)
        if old is None or trial["stage"] == "full" or old["stage"] != "full":
            selected[name] = trial
    frames = {}
    provenance = []
    for name, trial in selected.items():
        safe_component(name)
        if trial["status"] != "ok" or "predictions" not in trial:
            continue
        path = Path(trial["predictions"])
        if not path.is_absolute() and not path.exists():
            path = root / path
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != trial["predictions_sha256"]:
            raise ValueError(f"prediction artifact hash mismatch: {name}")
        frame = pd.read_parquet(path)
        if frame.duplicated(KEYS).any():
            raise ValueError("duplicate prediction keys")
        frames[name] = frame
        provenance.append({"id": name, "trial_number": trial["trial_number"],
                           "stage": trial["stage"], "sha256": digest})
    if not frames:
        raise ValueError("no successful development predictions; run experiments first")
    return selected, frames, provenance, full


def build_report(data_name, out_dir=None, *, root="."):
    """Read verified trial archives, preferring full runs over screens per spec ID.

    Corrections cover ALL full attempts, not just the latest displayed attempt.
    Screen-only rows have no adjusted p-value and cannot support a claim.
    """
    safe_component(data_name)
    root = Path(root)
    out = Path(out_dir) if out_dir else root / "reports" / data_name
    out.mkdir(parents=True, exist_ok=True)
    calibration = out / "calibration"
    calibration.mkdir(exist_ok=True)
    selected, frames, provenance, full = verified_predictions(data_name, root=root)
    adjusted = {t["trial_number"]: t for t in full}
    pd.DataFrame(provenance).to_csv(out / "provenance.csv", index=False)
    # Market reliability uses the longest available development sample.
    base = max(frames.values(), key=len).copy()
    base["p"] = base.p_market
    plots = {"f0_market": base, **frames}
    for name, frame in plots.items():
        table = reliability_table(frame.p, frame.outcome)
        fig, (ax, counts) = plt.subplots(2, 1, figsize=(7, 7), sharex=True,
                                        gridspec_kw={"height_ratios": [3, 1]})
        ax.plot([0, 1], [0, 1], "--", color="gray", label="Perfect calibration")
        ax.plot(table.mean_p, table.freq, "o-", color=COLORS[0], label=name)
        ax.set(ylabel="Observed YES frequency", ylim=(0, 1), title=f"{name}\n{SCOPE}")
        ax.legend(fontsize=8)
        counts.bar(table.mean_p, table["count"], width=0.07, color=COLORS[0])
        counts.set(xlabel="Forecast probability", ylabel="Bin count", xlim=(0, 1))
        _save(fig, calibration / f"{name}.png")
    rows = [{"forecaster": "f0_market", "stage": "reference longest DEV sample",
             "status": "ok", "log_loss": float(log_loss_vec(base.p, base.outcome).mean()),
             "brier": brier(base.p, base.outcome), "ece": ece(base.p, base.outcome),
             "mean_diff": 0.0, "ci_lo": 0.0, "ci_hi": 0.0, "n": len(base),
             "vs_jev": "BLOCKED: no common Jev rows"}]
    slices = []
    for name, trial in selected.items():
        if name not in frames:
            rows.append({"forecaster": name, "stage": trial["stage"], "status": "BLOCKED",
                         "reason": trial.get("reason", trial["status"]), "vs_jev": "BLOCKED"})
            continue
        frame = frames[name]
        n_boot, seed = _settings(trial)
        metrics = trial["metrics"]
        point_metrics = {"log_loss": float(log_loss_vec(frame.p, frame.outcome).mean()),
                         "brier": brier(frame.p, frame.outcome)}
        for metric, value in point_metrics.items():
            if not math.isclose(value, metrics[metric], rel_tol=0, abs_tol=1e-12):
                raise ValueError(f"prediction artifact/metric mismatch: {name} {metric}")
        stats = {key: metrics[key] for key in (
            "log_loss", "market_log_loss", "brier", "ece", "mean_diff", "ci_lo", "ci_hi",
            "p_one_sided", "n", "n_blocks")}
        correction = adjusted.get(trial["trial_number"], {})
        rows.append({"forecaster": name, "stage": trial["stage"], "status": "ok",
                     **stats, "raw_p": metrics["p_one_sided"],
                     "n_boot": n_boot, "seed": seed, "trial_number": trial["trial_number"],
                     "metrics_source": "archived trial",
                     "holm_p": correction.get("holm_p"), "bh_q": correction.get("bh_q"),
                     "vs_jev": "BLOCKED: no common Jev rows"})
        sliced = frame.assign(time_to_resolution=pd.cut(
            frame.hours_to_close, [-float("inf"), 24, 72, 168, float("inf")],
            labels=["<=24h", "24-72h", "72-168h", ">168h"]))
        for dimension in ("category", "price_band", "time_to_resolution"):
            for label, group in sliced.groupby(dimension, observed=True):
                slices.append({"forecaster": name, "stage": trial["stage"],
                               "dimension": dimension, "bucket": str(label),
                               "n_boot": n_boot, "seed": seed,
                               **_comparison(group, group.p_market, n_boot=n_boot, seed=seed)})
    # Include F0 on exactly Jev's available keys, even when F0's display
    # sample comes from a different (longer) development archive.
    if "f2_jev" in frames:
        jev = frames["f2_jev"]
        for row in rows:
            name = row["forecaster"]
            if name == "f0_market":
                common = jev.copy()
                common["p_jev"] = common.p
                common["p"] = common.p_market
            elif name in frames:
                common = frames[name].merge(jev[KEYS + ["p"]], on=KEYS,
                                            suffixes=("", "_jev"), validate="one_to_one")
            else:
                continue
            comparison_trial = selected["f2_jev"] if name == "f0_market" else selected[name]
            if comparison_trial["evaluation"] != selected["f2_jev"]["evaluation"]:
                row.update(vs_jev="BLOCKED: mismatched evaluation settings")
                continue
            n_boot, seed = _settings(comparison_trial)
            if len(common):
                row.update(vs_jev="DEV paired rows", jev_n_boot=n_boot, jev_seed=seed)
                row.update({f"jev_{k}": v for k, v in
                            _comparison(common, common.p_jev, n_boot=n_boot, seed=seed).items()})
    jev_rows = [row for row in rows if "jev_p_one_sided" in row]
    for row, hp, bq in zip(jev_rows, holm([r["jev_p_one_sided"] for r in jev_rows]),
                           bh([r["jev_p_one_sided"] for r in jev_rows])):
        row.update(jev_holm_p=float(hp), jev_bh_q=float(bq))
    benchmark = pd.DataFrame(rows)
    for column in ("jev_n_boot", "jev_seed"):
        if column not in benchmark:
            benchmark[column] = None
    benchmark.to_csv(out / "benchmark.csv", index=False)
    pd.DataFrame(slices).to_csv(out / "slices.csv", index=False)
    three = []
    names = ["f2_jev", "f3_local", "full_strategy"]
    common = None
    if all(n in frames for n in names):
        common = frames[names[0]][KEYS]
        for name in names[1:]:
            common = common.merge(frames[name][KEYS], on=KEYS, validate="one_to_one")
    mismatched = (all(n in frames for n in names) and
                  any(selected[n]["evaluation"] != selected[names[0]]["evaluation"]
                      for n in names[1:]))
    for name in names:
        settings = dict(zip(("n_boot", "seed"), _settings(selected[name]))) if name in frames else {
            "n_boot": None, "seed": None}
        if mismatched:
            three.append({"forecaster": name, **settings,
                          "status": "BLOCKED: mismatched evaluation settings"})
        elif common is None or common.empty:
            three.append({"forecaster": name, **settings,
                          "status": "BLOCKED: same-row three-way unavailable",
                          "n": 0, "log_loss": None})
        else:
            aligned = frames[name].merge(common, on=KEYS, validate="one_to_one")
            three.append({"forecaster": name, **settings, "status": "DEV common rows",
                          "log_loss": float(log_loss_vec(aligned.p, aligned.outcome).mean()),
                          **_comparison(aligned, aligned.p_market, **settings)})
    three = pd.DataFrame(three)
    three.to_csv(out / "three_way.csv", index=False)
    settings_present = sorted({_settings(t) for name, t in selected.items() if name in frames})
    settings_text = ("## Statistical settings\n\n" +
                     "; ".join(f"n_boot={n_boot}, seed={seed}" for n_boot, seed in settings_present) +
                     ". Vs-F0 CIs, raw p and Holm/BH all come from the same archived trial "
                     "bootstraps; Holm/BH cover the full trial family. Pairwise comparisons "
                     "require identical evaluation settings.\n\n")
    benchmark_text = (f"# Benchmark — {SCOPE}\n\nNegative differences favor the model. "
                      "Each F0 comparison uses exactly the model's rows. Screen rows are "
                      "partial DEV; Holm/BH cover all full attempts, including repeats. "
                      "CIs use paired scheduled-close-week blocks, crossed with cluster "
                      "only when present in the prediction archive. Cash-accounting fallback "
                      "clusters never change statistical blocks. "
                      "Slices are exploratory, unadjusted. Jev pairwise corrections, when present, "
                      "cover displayed pairs only: separate vs-Jev family; not part of the vs-F0 correction. "
                      "They support no preregistered claim.\n\n" + settings_text + _markdown(benchmark) +
                      "\n\n## Same-row three-way comparison\n\n" + _markdown(three) + "\n")
    (out / "benchmark.md").write_text(benchmark_text)
    # A killed full strategy is reported on its screen only; never silently replace it.
    strategy = frames.get("full_strategy")
    if strategy is None:
        strategy = base.iloc[:0].copy()
    else:
        strategy = strategy.copy()
    missing_se = "p_se" not in strategy
    simulation_reason = None
    if strategy.empty:
        simulation_reason = "no full-strategy predictions"
    elif missing_se or strategy.p_se.isna().any():
        simulation_reason = "stored probability SE unavailable"
    elif not (strategy.is_real_money & ~strategy.source.eq("manifold")
              & strategy.horizon_h.eq(24)).any():
        simulation_reason = "no eligible cash-market rows"
    # Empty accounting supplies plot/CSV schemas only, never substitutes zero
    # uncertainty for an actual forecast with missing SE.
    # Statistical comparisons must retain the archive's dependence blocks.
    # Event/contract fallback clusters are for cash exposure accounting only.
    accounting = (strategy if simulation_reason is None else strategy.iloc[:0]).copy()
    if "p_se" not in accounting:
        accounting["p_se"] = pd.Series(dtype=float)
    if "cluster_id" not in accounting:
        accounting["cluster_id"] = accounting.event_id.fillna(accounting.contract_id)
    cfg = load_config()
    result = run_backtest(accounting, cfg)
    no_aec = run_backtest(accounting, cfg, use_aec=False)
    ablations = []
    for name in ["full_no_calibration", "full_hedge", "full_minus_f1_base_rate",
                 "full_minus_h_flb", "full_minus_f7_consistency"]:
        row = {"ablation": name, "status": "BLOCKED: no stored predictions",
               "n_boot": None, "seed": None}
        if name in frames and len(strategy):
            if selected[name]["evaluation"] != selected["full_strategy"]["evaluation"]:
                row["status"] = "BLOCKED: mismatched evaluation settings"
                ablations.append(row)
                continue
            n_boot, seed = _settings(selected[name])
            aligned = strategy.merge(frames[name][KEYS + ["p"]], on=KEYS,
                                     suffixes=("", "_other"), validate="one_to_one")
            if len(aligned):
                row = {"ablation": name, "status": "DEV paired rows",
                       "full_strategy_stage": selected["full_strategy"]["stage"],
                       "ablation_stage": selected[name]["stage"],
                       "n_boot": n_boot, "seed": seed,
                       **_comparison(aligned, aligned.p_other, n_boot=n_boot, seed=seed)}
        ablations.append(row)
    for name, kwargs in [("without_aec", {"use_aec": False}),
                         ("without_clusters", {"use_clusters": False}),
                         ("without_shrinkage", {"use_shrinkage": False})]:
        reason = simulation_reason
        if name == "without_shrinkage" and reason is None and not (strategy.p_se > 0).any():
            reason = "no nonzero probability SE"
        if reason is not None:
            ablations.append({"ablation": name, "status": f"BLOCKED: {reason}"})
            continue
        alternative = run_backtest(accounting, cfg, **kwargs)
        ablations.append({"ablation": name, "status": "DEV costed simulation",
                          "total_pnl": alternative.total_pnl,
                          "pnl_diff_full_minus_ablation": result.total_pnl - alternative.total_pnl})
    pd.DataFrame(ablations).to_csv(out / "ablations.csv", index=False)
    result.monthly_pnl.to_csv(out / "monthly_pnl.csv", index=False)
    sensitivity = cost_sensitivity(accounting, cfg)
    sensitivity["status"] = (f"BLOCKED: {simulation_reason}" if simulation_reason
                             else "DEV costed simulation")
    if simulation_reason:
        sensitivity[["total_pnl", "roi_on_staked", "n_bets"]] = float("nan")
    sensitivity.to_csv(out / "cost_sensitivity.csv", index=False)
    write_paper_log(result, out / "paper_trades.csv")
    initial = cfg["sizing"]["bankroll"]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(result.equity_curve.resolved_at, result.equity_curve.equity - initial,
            color=COLORS[0])
    if result.n_bets == 0:
        ax.text(0.5, 0.5, f"BLOCKED: {simulation_reason}" if simulation_reason else "No eligible cash bets",
                transform=ax.transAxes, ha="center")
        ax.set_xticks([])
    equity_title = (f"Cash simulation BLOCKED: {simulation_reason}" if simulation_reason else
                    f"Costed cumulative PnL; max drawdown ${result.max_drawdown:.2f}")
    ax.set(title=f"{equity_title}\n{SCOPE}",
           xlabel="Resolution time (UTC)", ylabel="Cumulative PnL (USD)")
    _save(fig, out / "equity.png")
    fig, axes = plt.subplots(2, 1, figsize=(8, 7))
    for item, label, color in [(result, "AEC", COLORS[0]), (no_aec, "Without AEC", COLORS[1])]:
        axes[0].plot(item.equity_curve.resolved_at, item.equity_curve.equity - initial,
                     label=label, color=color)
    axes[0].set(title=f"Costed AEC comparison\n{SCOPE}", ylabel="Cumulative PnL (USD)",
                xlabel="Resolution time (UTC)")
    axes[0].legend()
    axes[1].step(result.aec_history.resolved_at, result.aec_history.multiplier,
                 where="post", color=COLORS[2])
    axes[1].set(xlabel="Resolution time (UTC)", ylabel="AEC multiplier", ylim=(0, 1.05),
                title=f"AEC resolved shadow-return updates\n{SCOPE}")
    if result.aec_history.empty:
        axes[1].set_xticks([])
        if result.n_bets == 0:
            axes[0].set_xticks([])
            axes[0].text(0.5, 0.5, f"BLOCKED: {simulation_reason}", transform=axes[0].transAxes, ha="center")
        axes[1].text(0.5, 0.5, "No eligible resolved cash bets / no AEC updates",
                     transform=axes[1].transAxes, ha="center")
    _save(fig, out / "aec_effect.png")
    simulation_text = (f"BLOCKED: {simulation_reason}. No cash performance result is available. "
                       if simulation_reason else
                       f"Total PnL ${result.total_pnl:.2f}; maximum drawdown "
                       f"${result.max_drawdown:.2f}; bets {result.n_bets}. ")
    claims = [t for t in full if t["status"] == "ok" and t["metrics"]["ci_hi"] < 0
              and t["holm_p"] < 0.05]
    claims_text = "\n".join(f"- {t['id']} (trial {t['trial_number']}): PASS after Holm on DEV; "
                            f"difference {t['metrics']['mean_diff']:.6f}, "
                            f"Holm p {t['holm_p']:.6f}." for t in claims)
    if not claims_text:
        claims_text = "No full development experiments PASS after cumulative Holm correction."
    report = (f"# {data_name} — {SCOPE}\n\n"
              "No holdout result exists yet. The holdout is untouched; the success stopping "
              "rule is therefore NOT met. Synthetic results are engineering checks, not "
              "evidence of a real-market edge. All numbers below are DEV walk-forward.\n\n"
              "## Claims supported by evidence\n\n" + claims_text + "\n\n" + benchmark_text +
              "\n## Costed paper simulation\n\n"
              f"Full strategy stage: {selected.get('full_strategy', {}).get('stage', 'unavailable')}. "
              + simulation_text +
              f"Costs/settings: `{json.dumps({'costs': cfg['costs'], 'sizing': cfg['sizing']}, sort_keys=True)}`. "
              "Synthetic and Manifold observations are not eligible for cash PnL. "
              f"Stored probability SE absent: {missing_se}. "
              "Risk ablations require eligible cash rows; shrinkage additionally requires "
              "stored nonzero SE. Unavailable comparisons are BLOCKED. "
              "Cash exposure clusters use stored IDs or ex-ante event IDs (contract fallback); "
              "statistical comparisons preserve the original archived blocks. "
              "Equity carries unsettled purchases at acquisition cost.\n\n"
              "![Costed equity](equity.png)\n\n![AEC comparison](aec_effect.png)\n\n"
              "## Artifacts and limits\n\n"
              "[Slices](slices.csv), [ablations](ablations.csv), "
              "[monthly PnL](monthly_pnl.csv), [27 cost scenarios](cost_sensitivity.csv), "
              "[paper log](paper_trades.csv), [prediction provenance](provenance.csv). "
              "Missing ablation predictions remain BLOCKED; no additional experiments "
              "are run by reporting. External model contamination must be audited before "
              "any claim; aggregate metrics do not establish uncontaminated performance.\n\n"
              "## Reliability diagrams (with bin counts)\n\n" +
              "\n\n".join(f"![{name}](calibration/{name}.png)" for name in plots) + "\n")
    (out / "REPORT.md").write_text(report)
    return out
