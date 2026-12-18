#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_OFFLINE=1
if [[ ! -x .venv/bin/python ]]; then
  PYTHON_BIN="${PYTHON_BIN:-$(command -v python3.12 || command -v python3)}"
  uv venv --offline -p "$PYTHON_BIN" .venv
fi
uv pip install --offline --python .venv/bin/python -r backend/requirements.txt
.venv/bin/python -c "import fastapi, PIL, uvicorn, xlsxwriter, pytest, httpx"
