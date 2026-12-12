"""Append-only pre-registration and deterministic development-only experiments.

Workers only compute. The parent owns journal writes and holdout-lock creation.
All repeated full trials, including adaptive combinations, enter the correction
family. Development selection is exploratory; no locked-holdout claim is made.
"""

import hashlib
import json
import subprocess
import time
import tomllib
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import pandas as pd

from pp.data.store import safe_component
from pp.forecasters import REGISTRY
from pp.hardware import detect
from pp.harness.bootstrap import block_ids, paired_block_bootstrap
from pp.harness.multitest import bh, holm
from pp.harness.runner import walk_forward_predict
from pp.harness.splits import dev_frame, lock_holdout, walk_forward_folds
from pp.scoring import brier_vec, ece, log_loss_vec
from pp.strategy import FullStrategyForecaster

PASS_THRESHOLD = "ci_hi < 0 and holm_p < 0.05"
SCREEN_THRESHOLD = "mean_diff >= 0 and p_one_sided > 0.5"
KEYS = ["contract_id", "snapshot_ts", "horizon_h"]


def spec_hash(spec):
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def _now():
    return pd.Timestamp.now(tz="UTC").isoformat()


def _commit():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _append(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(text)
        stream.flush()


def _records(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if (
        path.exists()) else []


def _validate(spec):
    required = {"id", "hypothesis", "forecaster", "features", "comparator", "metric", "data",
                "horizons", "pass_threshold", "screen_threshold"}
    if not required <= spec.keys():
        raise ValueError(f"missing spec fields: {sorted(required - spec.keys())}")
    safe_component(spec["id"])
    if spec["forecaster"] not in REGISTRY or spec["comparator"] != "f0_market":
        raise ValueError("need a registered forecaster and f0_market comparator")
    if spec["metric"] != "log_loss" or spec["pass_threshold"] != PASS_THRESHOLD:
        raise ValueError("unsupported metric/pass threshold; thresholds are never evaluated as code")
    if spec["screen_threshold"] != SCREEN_THRESHOLD:
        raise ValueError("unsupported screen kill threshold")
    from pp.data.build import FEATURE_COLUMNS, METADATA_COLUMNS
    if not isinstance(spec["features"], list) or set(spec["features"]) - {*FEATURE_COLUMNS, *METADATA_COLUMNS}:
        raise ValueError("spec features must use the ex-ante allow-list")
    forbidden = {"outcome", "resolved_ts"}
    if forbidden.intersection(spec["features"]):
        raise ValueError("label features forbidden")
    if not spec["horizons"] or any(h < 0 for h in spec["horizons"]):
        raise ValueError("need nonnegative horizons")
    return spec


def _summary(rows, n_boot, seed):
    a = log_loss_vec(rows.p, rows.outcome)
    b = log_loss_vec(rows.p_market, rows.outcome)
    return {
        "log_loss": float(a.mean()), "market_log_loss": float(b.mean()),
        "brier": float(brier_vec(rows.p, rows.outcome).mean()),
        "market_brier": float(brier_vec(rows.p_market, rows.outcome).mean()),
        "ece": ece(rows.p, rows.outcome), "market_ece": ece(rows.p_market, rows.outcome),
        **paired_block_bootstrap(a, b, block_ids(rows), n_boot=n_boot, seed=seed),
    }


def _compute(spec, dev, stage, settings):
    """Top-level picklable worker; no journal/registry mutation or holdout access."""
    started = time.monotonic()
    trial = {"id": spec["id"], "spec_hash": spec_hash(spec), "stage": stage,
             "timestamp": _now(), "git_commit": _commit(), "status": "error",
             "metrics": None, "uncontaminated": None, "killed": False}
    predictions = pd.DataFrame()
    try:
        frame = dev.loc[dev.horizon_h.isin(spec["horizons"])].copy()
        folds = list(walk_forward_folds(frame, min_train_resolved=settings["min_train_resolved"]))
        if not folds:
            raise ValueError("no eligible development folds")
        if stage == "screen":
            # Truncate test dates, retaining all earlier history for fitting.
            end = folds[max(1, len(folds) // 2) - 1][1]
            frame = frame.loc[frame.snapshot_ts < end].copy()
        factory = REGISTRY[spec["forecaster"]]
        if "members" in spec:
            factory = partial(FullStrategyForecaster, members=spec["members"])
        kwargs = {"min_train_resolved": settings["min_train_resolved"], "seed": settings["seed"]}
        model = walk_forward_predict(factory, frame, **kwargs)
        if model.attrs.get("status") == "blocked":
            trial.update(status="blocked", reason=model.attrs["reason"])
        else:
            baseline = walk_forward_predict(REGISTRY[spec["comparator"]], frame, **kwargs)
            predictions = model.merge(baseline[KEYS + ["p"]].rename(columns={"p": "p_market"}),
                                      on=KEYS, validate="one_to_one")
            predictions = predictions.merge(frame, on=KEYS, validate="one_to_one")
            if len(predictions) != len(model) or predictions.empty:
                raise ValueError("unaligned or empty model/comparator predictions")
            predictions["log_loss"] = log_loss_vec(predictions.p, predictions.outcome)
            predictions["market_log_loss"] = log_loss_vec(predictions.p_market, predictions.outcome)
            predictions["brier"] = brier_vec(predictions.p, predictions.outcome)
            # ECE is a bin-level aggregate, not an observation-wise loss.
            metrics = _summary(predictions, settings["n_boot"], settings["seed"])
            trial.update(status="ok", metrics=metrics)
            trial["killed"] = bool(stage == "screen" and metrics["mean_diff"] >= 0
                                   and metrics["p_one_sided"] > 0.5)
            if "contaminated" in predictions:
                clean = predictions.loc[~predictions.contaminated]
                trial["uncontaminated"] = (_summary(clean, settings["n_boot"], settings["seed"])
                                            if len(clean) else {"n": 0, "status": "unavailable"})
    except Exception as exc:  # noqa: BLE001 - journal every failed authorized trial
        trial.update(status="error", reason=f"{type(exc).__name__}: {exc}")
    trial["runtime"] = time.monotonic() - started
    return trial, predictions


class ExperimentRunner:
    """Injectable repository paths and evaluation settings for offline tests."""

    def __init__(self, root=".", *, specs_dir=None, log_path=None, trials_path=None,
                 derived_dir=None, lock_path=None, min_train_resolved=200,
                 n_boot=2000, seed=12345, trial_label=None):
        self.trial_label = trial_label
        self.root = Path(root)
        self.specs_dir = Path(specs_dir) if specs_dir else self.root / "experiments/specs"
        self.log_path = Path(log_path) if log_path else self.root / "experiments/LOG.md"
        self.trials_path = Path(trials_path) if trials_path else self.root / "experiments/trials.jsonl"
        self.derived_dir = Path(derived_dir) if derived_dir else self.root / "data/derived"
        self.lock_path = Path(lock_path) if lock_path else self.root / "experiments/HOLDOUT_LOCK.json"
        self.settings = {"min_train_resolved": min_train_resolved, "n_boot": n_boot, "seed": seed}

    def specs(self):
        return {s["id"]: s for s in (self._read(p) for p in sorted(self.specs_dir.glob("*.toml")))}

    @staticmethod
    def _read(path):
        return _validate(tomllib.loads(Path(path).read_text()))

    def registrations(self):
        prefix = "PRE-REGISTRATION "
        return [json.loads(line[len(prefix):]) for line in self.log_path.read_text().splitlines()
                if line.startswith(prefix)] if self.log_path.exists() else []

    def register(self, spec_path):
        spec = self._read(spec_path)
        digest = spec_hash(spec)
        if any(r["id"] == spec["id"] and r["spec_hash"] == digest for r in self.registrations()):
            matches = [r for r in self.registrations() if r["id"] == spec["id"]
                       and r["spec_hash"] == digest]
            if matches[-1]["evaluation"] != self.settings:
                raise ValueError("identical spec registered with different evaluation settings")
            return matches[-1]
        record = {"id": spec["id"], "timestamp": _now(), "spec_hash": digest,
                  "git_commit": _commit(), "spec": spec, "evaluation": self.settings}
        _append(self.log_path, f"\n## PRE-REGISTRATION: {spec['id']}\n\nPRE-REGISTRATION "
                + json.dumps(record, sort_keys=True) + "\n")
        return record

    def _registered(self, spec):
        matches = [r for r in self.registrations() if r["id"] == spec["id"]
                   and r["spec_hash"] == spec_hash(spec)]
        if not matches or matches[-1]["evaluation"] != self.settings:
            raise ValueError("identical pre-registration and evaluation settings required")

    def _load_dev(self, data_name):
        safe_component(data_name)
        # Builds historically used one root; source-specific subdirectories also work.
        directory = self.derived_dir / data_name
        if not (directory / "MANIFEST.json").exists():
            directory = self.derived_dir
        manifest = json.loads((directory / "MANIFEST.json").read_text())
        entry = manifest["snapshots"]
        if entry["build_params"]["source"] != data_name:
            raise ValueError("dataset name differs from manifest source")
        path = directory / "snapshots.parquet"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError("snapshot artifact hash mismatch")
        frame = pd.read_parquet(path)
        # Hash stable manifest provenance, excluding volatile build time/commit.
        provenance = {k: entry[k] for k in ("sha256", "input_raw_sha256", "build_params")}
        frame.attrs["dataset_manifest_hash"] = spec_hash(provenance)
        lock_path = self.lock_path if data_name == "synthetic" else (
            self.lock_path.parent / data_name / self.lock_path.name)
        lock = lock_holdout(frame, lock_path)
        return dev_frame(frame, lock), frame.attrs["dataset_manifest_hash"]

    def _save(self, result, data_name, data_hash):
        trial, predictions = result
        trial.update(data=data_name, data_hash=data_hash, evaluation=self.settings)
        if self.trial_label is not None:
            trial["label"] = self.trial_label
        trials = _records(self.trials_path)
        trial["trial_number"] = len(trials) + 1
        if not predictions.empty:
            directory = self.derived_dir / "preds"
            directory.mkdir(parents=True, exist_ok=True)
            stem = f"{trial['id']}_{data_name}"
            archive = directory / f"{stem}_{trial['stage']}_{trial['trial_number']}.parquet"
            predictions.to_parquet(archive, index=False)
            predictions.to_parquet(directory / f"{stem}.parquet", index=False)
            trial["predictions"] = str(archive)
            trial["predictions_sha256"] = hashlib.sha256(archive.read_bytes()).hexdigest()
        _append(self.trials_path, json.dumps(trial, sort_keys=True, allow_nan=False) + "\n")
        return trial

    def _was_killed(self, spec, data_name, data_hash):
        return any(t["id"] == spec["id"] and t["spec_hash"] == spec_hash(spec)
                   and t["data"] == data_name and t["data_hash"] == data_hash
                   and t.get("killed") for t in _records(self.trials_path))

    def run(self, spec_id, data_name, stage="screen"):
        if stage not in {"screen", "full"}:
            raise ValueError("stage must be screen or full")
        spec = self.specs()[spec_id]
        if spec["data"] != data_name:
            raise ValueError("dataset differs from pre-registered spec data")
        self._registered(spec)
        dev, digest = self._load_dev(data_name)
        if stage == "full" and self._was_killed(spec, data_name, digest):
            raise ValueError("screen killed this experiment; full run refused")
        return self._save(_compute(spec, dev, stage, self.settings), data_name, digest)

    def run_all(self, data_name, workers=None, spec_ids=None):
        specs = [s for key, s in self.specs().items()
                 if s["data"] == data_name and (spec_ids is None or key in spec_ids)]
        for spec in specs:
            self._registered(spec)
        if not specs:
            return []
        dev, digest = self._load_dev(data_name)
        workers = workers if workers is not None else detect()["physical_cores"] or 1
        results = []
        with ProcessPoolExecutor(max_workers=workers) as pool:
            # map preserves spec order; seeds are independent of worker/process IDs.
            screens = pool.map(_compute, specs, [dev] * len(specs), ["screen"] * len(specs),
                               [self.settings] * len(specs))
            survivors = []
            for spec, result in zip(specs, screens):
                trial = self._save(result, data_name, digest)
                results.append(trial)
                if trial["status"] == "ok" and not self._was_killed(spec, data_name, digest):
                    survivors.append(spec)
            full = pool.map(_compute, survivors, [dev] * len(survivors),
                            ["full"] * len(survivors), [self.settings] * len(survivors))
            for result in full:
                results.append(self._save(result, data_name, digest))
        return results

    def _adjusted(self, data_name):
        trials = [t for t in _records(self.trials_path) if t["data"] == data_name]
        full = [t for t in trials if t["stage"] == "full"]
        # Failed/unavailable full attempts remain in the family conservatively at p=1.
        pvals = [t["metrics"]["p_one_sided"] if t["status"] == "ok" else 1.0 for t in full]
        for t, hp, bq in zip(full, holm(pvals), bh(pvals)):
            t.update(holm_p=float(hp), bh_q=float(bq))
        return trials, full

    def finalize(self, data_name, round_name):
        safe_component(round_name)
        trials, full = self._adjusted(data_name)
        # Selection uses ALL prior development full trials. Freeze the selection
        # and its provenance in a new spec BEFORE computing the adaptive model.
        registered_specs = {r["spec_hash"]: r["spec"] for r in self.registrations()}
        survivors = [registered_specs[t["spec_hash"]] for t in full if t["holm_p"] < 0.10]
        members = sorted({s["forecaster"] for s in survivors
                          if not s["forecaster"].startswith("full_")
                          and not getattr(REGISTRY[s["forecaster"]], "requires_external", False)})
        features = sorted({f for s in survivors if s["forecaster"] in members
                           for f in s["features"]} | {"market_p"})
        combo_id = f"full_survivors_{round_name}_{data_name}"
        combo_path = self.specs_dir / f"{combo_id}.toml"
        if not combo_path.exists():
            spec = {"id": combo_id, "hypothesis": "Development-selected experts may capture "
                    "complementary market errors; adaptive exploratory combination, not confirmation.",
                    "forecaster": "full_strategy", "members": members, "features": features,
                    "comparator": "f0_market", "metric": "log_loss", "data": data_name,
                    "horizons": [24, 72, 168], "pass_threshold": PASS_THRESHOLD,
                    "screen_threshold": SCREEN_THRESHOLD,
                    "selection_trial_hashes": [spec_hash(t) for t in full]}
            self.specs_dir.mkdir(parents=True, exist_ok=True)
            combo_path.write_text(_toml(spec))
        # The frozen file can survive an interruption before registration or
        # execution. Resume from journal evidence, never from file existence.
        combo = self._read(combo_path)
        if combo["id"] != combo_id or combo["data"] != data_name:
            raise ValueError("survivor spec identity differs from requested round/dataset")
        digest = spec_hash(combo)
        if not any(r["id"] == combo_id and r["spec_hash"] == digest
                   for r in self.registrations()):
            self.register(combo_path)
        self._registered(combo)
        if not any(t["id"] == combo_id and t["spec_hash"] == digest
                   and t["data"] == data_name and t["stage"] == "full"
                   and t.get("evaluation") == self.settings
                   for t in _records(self.trials_path)):
            self.run(combo_id, data_name, "full")
        trials, full = self._adjusted(data_name)  # Include combination in the same family.
        adjusted = {t["trial_number"]: t for t in full}
        results = []
        for trial in trials:
            record = adjusted.get(trial["trial_number"], trial)
            if record["status"] != "ok":
                verdict = "BLOCKED" if record["status"] == "blocked" else "FAIL"
            elif record.get("killed"):
                verdict = "KILLED"
            elif record["stage"] != "full":
                continue
            else:
                verdict = "PASS" if (record["metrics"]["ci_hi"] < 0
                                      and record["holm_p"] < 0.05) else "FAIL"
            result = {**record, "verdict": verdict, "round": round_name,
                      "family_size": len(full), "scope": "DEV walk-forward, holdout untouched"}
            results.append(result)
            _append(self.log_path, f"\n## RESULTS: {record['id']} ({round_name})\n\n"
                    + "DEV walk-forward, holdout untouched\n\nRESULTS "
                    + json.dumps(result, sort_keys=True) + "\n")
        return results


def _toml(spec):
    # Our generated specs use only TOML-compatible JSON scalar/list values.
    return "\n".join(f"{k} = {json.dumps(v)}" for k, v in spec.items()) + "\n"


def register(spec_path, **kwargs):
    return ExperimentRunner(**kwargs).register(spec_path)


def run(spec_id, data_name, stage="screen", **kwargs):
    return ExperimentRunner(**kwargs).run(spec_id, data_name, stage)


def run_all(data_name, workers=None, **kwargs):
    return ExperimentRunner(**kwargs).run_all(data_name, workers)


def finalize(round_name, data_name="synthetic", **kwargs):
    return ExperimentRunner(**kwargs).finalize(data_name, round_name)
