#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Setup requires python3 >= 3.11.' >&2
  exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else "Setup requires python3 >= 3.11.")'
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
if [[ ! -e .env ]]; then
  cp .env.example .env
fi
.venv/bin/pp hardware
