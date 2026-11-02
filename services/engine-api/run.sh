#!/usr/bin/env bash
# Start the demo engine API on 127.0.0.1:8000 (local only).
set -euo pipefail
cd "$(dirname "$0")/../.."
exec .venv/bin/python -m uvicorn kana_engine.api.app:app --host 127.0.0.1 --port "${PORT:-8000}" "$@"
