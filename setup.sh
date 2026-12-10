#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
"${PYTHON:-python3.12}" -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
case "${1:-local}" in
  local) codex mcp add bili-study -- "$PWD/.venv/bin/python" "$PWD/plugin/server.py" ;;
  sites) .venv/bin/python sites/setup.py ;;
  *) echo 'Usage: ./setup.sh [local|sites]' >&2; exit 2 ;;
esac
