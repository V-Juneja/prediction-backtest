"""Pre-registration, cumulative correction, process determinism and holdout isolation."""

import json
from pathlib import Path

import pandas as pd
import pytest

from pp.data.build import build_snapshots, write_derived
from pp.data.synthetic import make_synthetic
from pp.experiments import ExperimentRunner, _toml, spec_hash
from pp.harness.multitest import bh, holm


@pytest.fixture(scope="module")
def snapshots():
    return build_snapshots(*make_synthetic(n_contracts=400, months=12, seed=15, flb_slope=0.3))


def prepare(root, frame, ids=("h_flb", "h_age")):
    runner = ExperimentRunner(root, min_train_resolved=20, n_boot=99)
    runner.specs_dir.mkdir(parents=True)
    for name in ids:
        source = Path("experiments/specs") / f"{name}.toml"
        (runner.specs_dir / source.name).write_text(source.read_text())
    write_derived(frame, "snapshots", root=runner.derived_dir,
                  manifest_root=root / "manifests", build_params={"source": "synthetic"})
    return runner


def register_all(runner):
    for path in sorted(runner.specs_dir.glob("*.toml")):
        runner.register(path)


def test_hash_is_canonical():
    assert spec_hash({"a": 1, "b": [2]}) == spec_hash({"b": [2], "a": 1})


def test_registration_required_and_edit_invalidates(tmp_path, snapshots):
    runner = prepare(tmp_path, snapshots)
    with pytest.raises(ValueError, match="pre-registration"):
        runner.run("h_age", "synthetic")
    path = runner.specs_dir / "h_age.toml"
    runner.register(path)
    before = runner.log_path.read_bytes()
    runner.register(path)  # Identical registrations are an idempotent no-op.
    assert runner.log_path.read_bytes() == before
    path.write_text(path.read_text().replace("New markets", "Recently created markets"))
    with pytest.raises(ValueError, match="pre-registration"):
        runner.run("h_age", "synthetic")
    runner.register(path)  # Changed hashes must be explicitly registered again.
    assert len(runner.registrations()) == 2


def test_run_rejects_dataset_mismatch_before_loading(tmp_path, snapshots, monkeypatch):
    runner = prepare(tmp_path, snapshots, ("h_age",))
    register_all(runner)

    def unexpected_load(data_name):
        pytest.fail("dataset mismatch must be rejected before loading data")

    monkeypatch.setattr(runner, "_load_dev", unexpected_load)
    before = runner.log_path.read_bytes()
    with pytest.raises(ValueError, match="dataset differs"):
        runner.run("h_age", "polymarket", "full")
    assert runner.log_path.read_bytes() == before
    assert not runner.trials_path.exists()
    assert not runner.lock_path.exists()


def test_run_all_selects_requested_dataset_only(tmp_path, snapshots, monkeypatch):
    runner = prepare(tmp_path, snapshots, ("f7_consistency", "h_age"))
    path = runner.specs_dir / "h_age.toml"
    spec = runner._read(path)
    spec["data"] = "polymarket"
    path.write_text(_toml(spec))
    runner.register(runner.specs_dir / "f7_consistency.toml")
    # A spec for another dataset need not be registered to run this dataset.
    trials = runner.run_all("synthetic", workers=1)
    assert trials
    assert {t["id"] for t in trials} == {"f7_consistency"}
    runner.register(path)

    def unexpected_load(data_name):
        pytest.fail("no matching specs: do not load data or start workers")

    monkeypatch.setattr(runner, "_load_dev", unexpected_load)
    before = runner.trials_path.read_bytes()
    assert runner.run_all("synthetic", workers=1, spec_ids=["h_age"]) == []
    assert runner.run_all("manifold", workers=1) == []
    assert runner.trials_path.read_bytes() == before


@pytest.mark.parametrize("boundary", ["register", "run"])
def test_finalize_resumes_frozen_combination(tmp_path, snapshots, monkeypatch, boundary):
    runner = prepare(tmp_path, snapshots, ("h_flb",))
    register_all(runner)
    runner.run("h_flb", "synthetic", "full")

    def interrupted(*args, **kwargs):
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(runner, boundary, interrupted)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            runner.finalize("synthetic", "resume")
    combo_id = "full_survivors_resume_synthetic"
    combo_path = runner.specs_dir / f"{combo_id}.toml"
    frozen = combo_path.read_bytes()
    digest = spec_hash(runner._read(combo_path))
    registrations = [r for r in runner.registrations() if r["id"] == combo_id]
    assert len(registrations) == (1 if boundary == "run" else 0)
    before = runner.log_path.read_bytes(), runner.trials_path.read_bytes()

    results = runner.finalize("synthetic", "resume")
    assert any(r["id"] == combo_id and r["stage"] == "full" for r in results)
    assert combo_path.read_bytes() == frozen
    assert runner.log_path.read_bytes().startswith(before[0])
    assert runner.trials_path.read_bytes().startswith(before[1])
    registrations = [r for r in runner.registrations() if r["id"] == combo_id]
    assert len(registrations) == 1
    assert registrations[0]["spec_hash"] == digest
    trials = [json.loads(line) for line in runner.trials_path.read_text().splitlines()]
    matching = [t for t in trials if t["id"] == combo_id and t["stage"] == "full"]
    assert len(matching) == 1
    assert matching[0]["spec_hash"] == digest
    assert registrations[0]["timestamp"] <= matching[0]["timestamp"]

    completed = runner.log_path.read_bytes(), runner.trials_path.read_bytes()
    runner.finalize("synthetic", "resume")
    assert runner.log_path.read_bytes().startswith(completed[0])
    assert runner.trials_path.read_bytes() == completed[1]
    assert combo_path.read_bytes() == frozen
    assert len([r for r in runner.registrations() if r["id"] == combo_id]) == 1
    assert not (runner.lock_path.parent / "HOLDOUT_USED.json").exists()


def test_journal_every_attempt_and_preserve_predictions(tmp_path, snapshots):
    runner = prepare(tmp_path, snapshots, ("h_flb", "f2_jev", "f3_local"))
    register_all(runner)
    a = runner.run("h_flb", "synthetic", "full")
    b = runner.run("h_flb", "synthetic", "full")
    for name in ("f2_jev", "f3_local"):
        assert runner.run(name, "synthetic", "full")["status"] == "blocked"
    trials = [json.loads(line) for line in runner.trials_path.read_text().splitlines()]
    assert len(trials) == 4
    _, family = runner._adjusted("synthetic")
    assert len(family) == 4  # Blocked full attempts must not shrink multiplicity.
    pvals = [t["metrics"]["p_one_sided"] if t["status"] == "ok" else 1 for t in family]
    assert [t["holm_p"] for t in family] == pytest.approx(holm(pvals))
    assert a["metrics"] == b["metrics"]
    assert a["predictions"] != b["predictions"]
    assert Path(a["predictions"]).exists()
    for trial in trials:
        assert any(r["id"] == trial["id"] and r["spec_hash"] == trial["spec_hash"]
                   and r["timestamp"] <= trial["timestamp"] for r in runner.registrations())
    assert not (runner.lock_path.parent / "HOLDOUT_USED.json").exists()
    locked = json.loads(runner.lock_path.read_text())["holdout_contract_ids"]
    assert not set(pd.read_parquet(a["predictions"]).contract_id).intersection(locked)


def test_cumulative_holm_includes_earlier_rounds(tmp_path, snapshots):
    runner = prepare(tmp_path, snapshots, ("h_flb",))
    register_all(runner)
    first = runner.run("h_flb", "synthetic", "full")
    runner.finalize("synthetic", "earlier")
    runner.run("h_flb", "synthetic", "full")
    before = runner.log_path.read_bytes(), runner.trials_path.read_bytes()
    results = runner.finalize("synthetic", "later")
    assert runner.log_path.read_bytes().startswith(before[0])
    assert runner.trials_path.read_bytes().startswith(before[1])
    full = [r for r in results if r["stage"] == "full" and r["status"] == "ok"]
    assert len(full) >= 4  # Earlier/later original trials AND both adaptive combinations.
    pvals = [r["metrics"]["p_one_sided"] for r in full]
    assert [r["holm_p"] for r in full] == pytest.approx(holm(pvals))
    assert [r["bh_q"] for r in full] == pytest.approx(bh(pvals))
    assert any(r["trial_number"] == first["trial_number"] for r in full)
    assert all(r["scope"] == "DEV walk-forward, holdout untouched" for r in results)


def test_worker_count_determinism(tmp_path, snapshots):
    outputs = []
    # Deliberately miscalibrated engineering fixture: balanced labels at price .2.
    # This ensures both screen and full stages exercise process determinism.
    frame = snapshots.copy()
    frame["market_p"] = 0.2
    frame["outcome"] = frame.contract_id.str.split(":").str[-1].astype(int) % 2
    for workers in (1, 2):
        runner = prepare(tmp_path / str(workers), frame)
        register_all(runner)
        trials = runner.run_all("synthetic", workers=workers)
        assert all(t["status"] == "ok" for t in trials)
        outputs.append([{k: t[k] for k in ("id", "spec_hash", "stage", "metrics", "killed",
                                                  "predictions_sha256")}
                        for t in trials])
    assert outputs[0] == outputs[1]
    assert any(t["stage"] == "full" for t in outputs[0])


def test_kill_rule_refuses_full(tmp_path, snapshots):
    runner = prepare(tmp_path, snapshots, ("f7_consistency",))
    register_all(runner)
    trial = runner.run("f7_consistency", "synthetic", "screen")
    assert trial["killed"]  # No logical ladders in this fixture: ties the market.
    with pytest.raises(ValueError, match="killed"):
        runner.run("f7_consistency", "synthetic", "full")


def test_hash_mismatch_and_error_journal(tmp_path, snapshots):
    runner = prepare(tmp_path, snapshots, ("h_age",))
    register_all(runner)
    runner.settings["min_train_resolved"] = 100000
    # Re-register evaluation settings under a changed spec; settings cannot silently drift.
    path = runner.specs_dir / "h_age.toml"
    spec = runner._read(path)
    spec["hypothesis"] += " No-data error fixture."
    path.write_text(_toml(spec))
    runner.register(path)
    trial = runner.run("h_age", "synthetic")
    assert trial["status"] == "error"
    assert len(runner.trials_path.read_text().splitlines()) == 1
    with (runner.derived_dir / "snapshots.parquet").open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        runner.run("h_age", "synthetic")
