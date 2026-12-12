#!/usr/bin/env bash
# Setup installs pip dependencies and requires network access.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
portable_files() {
  # --exclude-standard filters untracked files only. Also remove ignored files
  # from the index so previously tracked storage or secrets cannot enter a copy.
  python3 - <<'PY'
import subprocess
import sys


def paths(*args):
    return set(subprocess.check_output(["git", "ls-files", "-z", *args]).split(b"\0")) - {b""}


candidates = paths("--cached", "--others", "--exclude-standard")
ignored = paths("--cached", "--ignored", "--exclude-standard")
for path in sorted(candidates - ignored):
    sys.stdout.buffer.write(path + b"\0")
PY
}
if [[ "${1:-}" == --list-files && "$#" == 1 ]]; then
  portable_files
  exit 0
elif [[ "$#" != 0 ]]; then
  echo "Usage: $0 [--list-files]" >&2
  exit 2
fi
original="$PWD"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'echo "FAIL: clean-copy reproduction" >&2' ERR
mkdir -p "$tmp/repo"
portable_files | rsync -a --from0 --files-from=- ./ "$tmp/repo/"
cd "$tmp/repo"
bash scripts/setup.sh
# Verify the installed data package resolves inside this portable copy.
.venv/bin/python -I - <<'PY'
from pathlib import Path

import pp.data.build

assert Path(pp.data.build.__file__).resolve().is_relative_to(Path.cwd() / "src"), (
    "pp.data.build did not import from the portable copy")
PY
# Historical trials reference ignored prediction archives. Recompute in a fresh
# temporary journal; keep frozen specs, registrations and the holdout lock intact.
# The original journal remains the reference for exact comparisons below.
: > experiments/trials.jsonl
bash scripts/rerun.sh
.venv/bin/pp export-preds --data synthetic
.venv/bin/python -I scripts/verify_independent.py --data synthetic
.venv/bin/python -I - "$original" "$PWD" <<'PY'
import json
import sys


def trials(root):
    with open(root + "/experiments/trials.jsonl") as stream:
        return [json.loads(line) for line in stream if line.strip()]


original, copied = map(trials, sys.argv[1:])
metrics = ("log_loss", "brier", "ece", "mean_diff", "ci_lo", "ci_hi",
           "p_one_sided", "n", "n_blocks")
compared = 0
for trial in copied:
    if trial["stage"] != "full" or trial["status"] != "ok":
        continue
    counterpart = next((t for t in original if t["stage"] == "full" and t["status"] == "ok"
                        and all(t[k] == trial[k] for k in
                                ("spec_hash", "evaluation", "data_hash"))), None)
    if counterpart is None:
        continue
    for metric in metrics:
        assert trial["metrics"][metric] == counterpart["metrics"][metric], (
            trial["id"], metric, trial["metrics"][metric], counterpart["metrics"][metric])
    compared += 1
print(f"Compared {compared} full trials with exact metric equality")
assert compared >= 5, "need at least five matching full trials"
print("PASS: clean-copy reproduction")
PY
