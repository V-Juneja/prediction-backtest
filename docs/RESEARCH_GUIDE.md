# Research commands

The portable examples run without credentials or a private archive:

```bash
python -m pp.demo
python examples/execution_risk.py
```

The commands below use the experiment runner and local data directories. Run them from the repository root after installing the package.

## Build snapshots and run experiments

```bash
pp build --synthetic
pp register --all
pp run-all --data synthetic
pp finalize --data synthetic --round r1-synthetic
pp report --data synthetic
```

Snapshots use prices observed at or before each forecast time. Model inputs come from the feature allow-list in `pp.data.build`. Training history contains outcomes resolved strictly before the fold starts.

Registration records the specification hash and evaluation settings. Re-register after changing either. The runner journals blocked models and failed trials. Repeated full trials remain in the cumulative multiple-comparison family; survivor blends selected on development data remain exploratory.

```bash
pp run h_momentum --data synthetic --stage full
pp run-all --data synthetic --workers 2
```

The screening stage uses the first half of eligible monthly development folds. Previously rejected candidates cannot be rerun as full trials on the same dataset without the required registration changes. See `pp --help` and the command-specific help for available options.

## Verify generated results

```bash
pp export-preds --data synthetic
python -I scripts/verify_independent.py --data synthetic
pp verify --data synthetic
```

Exports include model identities, forecast keys, block IDs and trial settings. The independent verifier uses standard-library code to recompute point scores and bootstrap comparisons. It checks point metrics within 1e-9; bootstrap endpoints and one-sided probabilities have wider sampling tolerances.

`scripts/repro_clean.sh` copies the publishable file inventory into a temporary directory, installs dependencies and reruns the synthetic experiments. Its exact-comparison mode requires an existing local trial journal with matching full trials; that journal is not distributed. To check a public checkout without it, run the test suite and `python -m pp.demo`.

```bash
bash scripts/repro_clean.sh --list-files
```

## Add a forecaster

Implement `fit(history)` and `predict(current)` under `src/pp/forecasters/` and register a zero-argument factory. Fresh models are fitted for each chronological fold. Current inputs exclude outcomes, resolution times and post-event diagnostics.

A new specification should identify its inputs, data availability assumptions, forecast horizon, baseline, metric, costs and selection rule. Register it before inspecting evaluation outcomes. Offline registered models enter the no-lookahead test automatically; external adapters also need version, cache, cutoff and budget controls.

## Local archives

Raw response bytes live under `data/raw/`, with source URLs, request parameters, fetch times and SHA-256 sidecars. Derived snapshots and trial prediction archives are also local. Readers verify response hashes before use.

Historical scripts in `scripts/kalshi_*` have different input requirements. The [nested-threshold study](research/CASE_STUDY.md) documents one complete path, including its missing execution evidence. Other scoped experiments are described in [strategy evaluation notes](KALSHI_STRATEGY_EVALUATION.md) and [weather replication](WEATHER_REPLICATION.md).

The experiment runner's final holdout is contract-level and single-use. Neither the demo nor the development runner opens it. Historical exploratory studies are separate from that lock and should not be described as held-out confirmation.

## Optional adapters

Paid calls default to a zero budget. Jev transport, local model cutoffs and timestamped sports exports have additional restrictions; see [models](MODELS.md) and [adapter limitations](BLOCKED.md). Optional model or data access is not needed for the default examples.
