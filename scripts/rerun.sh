#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
mode=synthetic
fetch=false
for arg in "$@"; do
  case "$arg" in
    --synthetic) mode=synthetic ;;
    --real) mode=real ;;
    --fetch) fetch=true ;;
    *) echo "Usage: $0 [--synthetic|--real] [--fetch]" >&2; exit 2 ;;
  esac
done
pp="$PWD/.venv/bin/pp"
if [[ ! -x "$pp" ]]; then
  echo 'Run bash scripts/setup.sh first.' >&2
  exit 2
fi
round="rerun-$(date -u +%Y%m%dT%H%M%S)-$$"
run_dataset() {
  local dataset="$1"
  "$pp" register --all
  "$pp" run-all --data "$dataset" --label rerun
  "$pp" finalize --data "$dataset" --round "$round" --label rerun
  "$pp" report --data "$dataset"
  echo "Report: $PWD/reports/$dataset/REPORT.md"
  echo "Aggregates and PNGs: $PWD/reports/$dataset/"
}
if [[ "$mode" == synthetic ]]; then
  "$pp" build --synthetic
  run_dataset synthetic
else
  available=false
  for source in polymarket manifold; do
    if [[ "$fetch" == true ]]; then
      # Terms/robots gates remain authoritative; a refusal is never bypassed.
      if ! "$pp" fetch --source "$source"; then
        echo "$source fetch BLOCKED; trying existing licensed raw artifacts only." >&2
      fi
    fi
    if ! .venv/bin/python - "$source" <<'PY'
import sys
from pp.data.store import RawStore
sys.exit(0 if any(RawStore().iter_records(sys.argv[1])) else 1)
PY
    then
      echo "$source: BLOCKED (no raw data; see docs/BLOCKED.md)." >&2
      continue
    fi
    "$pp" build --source "$source"
    # Register dataset-specific copies before running; never reuse synthetic specs.
    .venv/bin/python - "$source" <<'PY'
import sys
from pp.experiments import ExperimentRunner, _toml
runner = ExperimentRunner()
for spec in list(runner.specs().values()):
    if spec['data'] != 'synthetic' or 'members' in spec:
        continue
    spec = {**spec, 'id': spec['id'] + '_' + sys.argv[1], 'data': sys.argv[1]}
    path = runner.specs_dir / (spec['id'] + '.toml')
    if not path.exists():
        path.write_text(_toml(spec))
PY
    run_dataset "$source"
    available=true
  done
  if [[ "$available" == false ]]; then
    echo 'Real rerun BLOCKED: supply permitted raw data; no real report fabricated.' >&2
    exit 2
  fi
fi
