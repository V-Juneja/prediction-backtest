"""Independent verification and deterministic portable prediction exports."""

import ast
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from pp.data.build import build_snapshots, write_derived
from pp.data.synthetic import make_synthetic
from pp.experiments import ExperimentRunner
from pp.export import export_predictions
from pp.report import build_report

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify_independent.py"


def portable_inventory(root):
    result = subprocess.run(
        ["bash", "scripts/repro_clean.sh", "--list-files"],
        cwd=root, capture_output=True, check=True,
    )
    return {Path(path.decode()) for path in result.stdout.split(b"\0") if path}


def test_portable_data_package(tmp_path):
    root = SCRIPT.parents[1]
    ignored = subprocess.run(
        ["git", "check-ignore", "-v", "src/pp/data/__init__.py"],
        cwd=root, capture_output=True, text=True, check=False,
    )
    # Git returns 1 when no ignore rule matches: this is the desired result.
    assert ignored.returncode == 1, ignored.stdout + ignored.stderr
    inventory = portable_inventory(root)
    required = {path.relative_to(root) for path in (root / "src/pp/data").rglob("*.py")}
    assert required and Path("src/pp/data/build.py") in required
    assert required <= inventory
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin"],
        input="\n".join(sorted(map(str, required))) + "\n",
        cwd=root, capture_output=True, text=True, check=False,
    )
    assert ignored.returncode == 1 and not ignored.stdout, ignored.stdout + ignored.stderr
    assert Path("data/README.md") in inventory
    # Copy the real script inventory, then import without the checkout's editable install.
    for relative in inventory:
        source = root / relative
        if source.is_file():
            target = tmp_path / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    result = subprocess.run(
        [sys.executable, "-I", "-c",
         ("import sys; from pathlib import Path; "
         "sys.path.insert(0, str(Path('src').resolve())); "
         "import pp.data.build; "
          "assert Path(pp.data.build.__file__).is_relative_to(Path.cwd())")],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_portable_inventory_excludes_storage_and_secrets(tmp_path):
    root = SCRIPT.parents[1]
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copy2(root / ".gitignore", tmp_path / ".gitignore")
    (tmp_path / "scripts").mkdir()
    shutil.copy2(root / "scripts/repro_clean.sh", tmp_path / "scripts/repro_clean.sh")
    included = {"data/README.md", "src/pp/data/__init__.py", "src/pp/data/build.py",
                "src/pp/data/sources/manifold.py", ".env.example"}
    excluded = {"data/raw/input.json", "data/derived/output.csv", "data/cache/response.json",
                "data/private.json", ".env", ".env.local", "secret.key", "secret.pem",
                "src/pp/data/__pycache__/build.pyc", "reports/synthetic/cache/response.json"}
    for name in included | excluded:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    # Ignore rules alone do not remove cached files from git ls-files output.
    # Even accidentally tracked storage and secrets must stay out of the copy.
    subprocess.run(
        ["git", "add", "--force", "data/raw/input.json", ".env", "secret.key"],
        cwd=tmp_path, check=True,
    )
    inventory = portable_inventory(tmp_path)
    assert {Path(name) for name in included} <= inventory
    assert not {Path(name) for name in excluded} & inventory


def test_independent_imports():
    allowed = {"argparse", "csv", "gzip", "json", "math", "random", "sys", "collections"}
    for node in ast.walk(ast.parse(SCRIPT.read_text())):
        if isinstance(node, ast.Import):
            assert all(alias.name in allowed for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0 and node.module in allowed


def test_independent_tiny_run(tmp_path):
    runner = ExperimentRunner(tmp_path, min_train_resolved=10, n_boot=19)
    runner.specs_dir.mkdir(parents=True)
    for name in ("f1_base_rate", "f7_consistency", "f2_jev"):
        path = runner.specs_dir / f"{name}.toml"
        path.write_text((Path("experiments/specs") / path.name).read_text())
        runner.register(path)
    frame = build_snapshots(*make_synthetic(n_contracts=100, months=12, seed=15))
    write_derived(frame, "snapshots", root=runner.derived_dir,
                  manifest_root=tmp_path / "manifests", build_params={"source": "synthetic"})
    for name in ("f1_base_rate", "f7_consistency", "f2_jev"):
        assert runner.run(name, "synthetic", "full")["status"] in {"ok", "blocked"}
    # Latest screen must not replace the full trial selected by reporting.
    runner.run("f1_base_rate", "synthetic", "screen")
    before = runner.trials_path.read_bytes()
    build_report("synthetic", root=tmp_path)
    export = export_predictions("synthetic", root=tmp_path)
    contents = export.read_bytes()
    assert export_predictions("synthetic", root=tmp_path).read_bytes() == contents
    assert runner.trials_path.read_bytes() == before
    rows = pd.read_csv(export)
    assert rows.equals(rows.sort_values(
        ["forecaster", "contract_id", "snapshot_ts", "horizon_h"]).reset_index(drop=True))
    assert rows.n_boot.eq(19).all() and rows.block_id.notna().all()
    command = [sys.executable, "-I", str(SCRIPT), "--data", "synthetic", "--root", str(tmp_path)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout
    path = tmp_path / "reports/synthetic/benchmark.csv"
    benchmark = pd.read_csv(path)
    index = benchmark.index[benchmark.trial_number.notna()][0]
    benchmark.loc[index, "log_loss"] += 1e-6
    benchmark.to_csv(path, index=False)
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 1 and "log_loss" in result.stdout
    with pytest.raises(ValueError, match="data/derived"):
        export_predictions("real", tmp_path / "reports/real.csv.gz", root=tmp_path)
    archive = next(runner.derived_dir.glob("preds/*full*.parquet"))
    with archive.open("ab") as stream:
        stream.write(b"tampered")
    with pytest.raises(ValueError, match="hash mismatch"):
        export_predictions("synthetic", root=tmp_path)


def test_verify_cli_propagates_exit_code(monkeypatch):
    from types import SimpleNamespace

    from pp.cli import main

    def run(command, *, check):
        assert command == [sys.executable, "-I", str(SCRIPT), "--data", "synthetic"]
        assert check is False
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(sys, "argv", ["pp", "verify", "--data", "synthetic"])
    monkeypatch.setattr(subprocess, "run", run)
    assert main() == 7
