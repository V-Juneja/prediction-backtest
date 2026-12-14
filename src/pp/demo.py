"""Credential-free forecasting demo using the production walk-forward harness.

Synthetic forecasts demonstrate evaluation mechanics, never real trading alpha.
"""

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from pp.data.build import build_snapshots
from pp.data.synthetic import make_synthetic
from pp.forecasters.f0_market import MarketForecaster
from pp.forecasters.f1_base_rate import BaseRateForecaster
from pp.forecasters.feature_logit import FeatureLogitForecaster
from pp.harness import block_ids, paired_block_bootstrap, walk_forward_predict
from pp.scoring import brier, log_loss, log_loss_vec, reliability_table


def run(output, seed=42, contracts=600, n_boot=500):
    """Build synthetic paths, fit on resolved history, score matched test rows."""
    if contracts < 100:
        raise ValueError("at least 100 contracts are needed for the demo")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    markets, prices = make_synthetic(n_contracts=contracts, months=18, seed=seed)
    frame = build_snapshots(markets, prices, horizons_hours=(24,))
    keys = ["contract_id", "snapshot_ts", "horizon_h"]
    factories = {
        "market": MarketForecaster,
        "base_rate": BaseRateForecaster,
        "logistic_recalibration": lambda: FeatureLogitForecaster([]),
    }
    joined = frame.copy()
    fold_counts = {}
    for name, factory in factories.items():
        predictions = walk_forward_predict(factory, frame, min_train_resolved=60, seed=seed)
        fold_counts[name] = predictions.fold.nunique()
        joined = joined.merge(predictions[keys + ["p"]].rename(columns={"p": name}),
                              on=keys, how="inner", validate="one_to_one")
    if joined.empty:
        raise ValueError("no common chronological test rows; increase contracts")
    joined = joined.sort_values(keys).reset_index(drop=True)
    labels = joined.outcome.to_numpy()
    blocks = block_ids(joined)
    metrics = []
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for name in factories:
        p = joined[name].to_numpy()
        comparison = paired_block_bootstrap(log_loss_vec(p, labels),
            log_loss_vec(joined.market, labels), blocks, n_boot=n_boot, seed=seed)
        metrics.append({"model": name, "log_loss": log_loss(p, labels),
            "brier": brier(p, labels), "test_rows": len(joined),
            "folds": int(fold_counts[name]), "paired_log_loss_vs_market": comparison})
        table = reliability_table(p, labels, n_bins=8)
        axes[0].plot(table.mean_p, table.freq, marker="o", label=name)
    axes[0].plot([0, 1], [0, 1], "k--", alpha=.5)
    axes[0].set(xlabel="Forecast probability", ylabel="Observed frequency",
                title="Synthetic calibration (matched test rows)", xlim=(0, 1), ylim=(0, 1))
    axes[0].legend(fontsize=7)
    axes[1].barh([r["model"] for r in metrics], [r["log_loss"] for r in metrics])
    axes[1].set(xlabel="Log loss — lower is better", title="Synthetic chronological evaluation")
    fig.savefig(output / "calibration.png", dpi=150)
    plt.close(fig)
    csv = joined[keys + ["outcome", "market", "base_rate", "logistic_recalibration"]].to_csv(index=False)
    (output / "predictions.csv").write_text(csv)
    result = {
        "data_kind": "SYNTHETIC_ENGINEERING_DEMO", "seed": seed,
        "requested_contracts": contracts, "snapshots": len(frame),
        "common_test_rows": len(joined), "bootstrap_repetitions": n_boot,
        "prediction_sha256": hashlib.sha256(csv.encode()).hexdigest(),
        "test_start_utc": joined.snapshot_ts.min().isoformat(),
        "test_end_utc": joined.snapshot_ts.max().isoformat(),
        "protocol": "Fresh models per monthly fold; training labels resolved strictly before fold start; one 24h snapshot per contract; matched test rows; whole scheduled-close week/event bootstrap.",
        "metrics": metrics,
        "limitations": ["Synthetic generator has deliberately distorted probabilities; performance is not evidence of real-market alpha.",
            "Expanding-window development evaluation; no final research holdout is opened.",
            "Intervals are exploratory and conditional on the chosen generator/models; no multiple-model winner claim.",
            "No fees, fills, trading or dollar profit inferred from probability scores."],
    }
    (output / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("reports/research/demo"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--contracts", type=int, default=600)
    parser.add_argument("--bootstrap", type=int, default=500)
    args = parser.parse_args()
    result = run(args.output, args.seed, args.contracts, args.bootstrap)
    print(f"SYNTHETIC demo: {result['common_test_rows']} matched test rows")
    for row in result["metrics"]:
        print(f"{row['model']}: log loss={row['log_loss']:.4f}, Brier={row['brier']:.4f}")
    print(f"Artifacts: {args.output.resolve()}")


if __name__ == "__main__":
    main()
