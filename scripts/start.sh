#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -x .venv/bin/uvicorn ]] || ./scripts/setup-venv.sh
host=127.0.0.1
if [[ "${SAIG28_LAN:-0}" == 1 ]]; then host=0.0.0.0; fi
exec .venv/bin/uvicorn backend.app:app --host "$host" --port 8728 --no-proxy-headers --no-access-log
