#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || ./setup.sh
exec .venv/bin/python -m uvicorn api:app --port 8600 "$@"
