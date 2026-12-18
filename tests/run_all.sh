#!/bin/bash
# Only run mutating integration tests against a fresh, loopback-only instance.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo '请先运行 ./scripts/setup-venv.sh 准备离线环境。' >&2
  exit 1
fi
export PYTHONDONTWRITEBYTECODE=1 SAIG28_LAN=0
python_bin="$PWD/.venv/bin/python"
sandbox="$(mktemp -d "${TMPDIR:-/tmp}/saig28-test.XXXXXXXX")"
server_pid=''
cleanup() {
  if [[ -n "$server_pid" ]]; then
    kill -TERM "$server_pid" 2>/dev/null || true
    wait "$server_pid" 2>/dev/null || true
  fi
  /usr/bin/trash "$sandbox"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
export TMPDIR="$sandbox"
unset SAIG28_TEST_PLANNER
if [[ "${SAIG28_TEST_REAL_PLANNER:-0}" != 1 ]]; then
  export SAIG28_TEST_PLANNER="$sandbox/planner-input"
  "$python_bin" -m tests.planner_fixture
  echo "Planner integration: isolated plan, quote and render fixtures from the two packaged venues"
fi
export SAIG28_DATA_DIR="$sandbox/unit"
"$python_bin" -m pytest -q -p no:cacheprovider tests/unit
export SAIG28_DATA_DIR="$sandbox/e2e"
"$python_bin" - <<'PY'
import socket
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("127.0.0.1", 8728))
    except OSError:
        raise SystemExit("8728 端口被占用。请先退出当前演示服务，测试不会修改正在运行的实例。")
PY
"$python_bin" -m uvicorn tests.planner_fixture:app --host 127.0.0.1 --port 8728 \
  --no-access-log --no-proxy-headers --log-level warning &
server_pid=$!
export SAIG28_TEST_PID="$server_pid"
"$python_bin" - <<'PY'
import os, time
from pathlib import Path
import httpx
with httpx.Client(trust_env=False, timeout=1) as client:
    for i in range(150):
        os.kill(int(os.environ["SAIG28_TEST_PID"]), 0)
        try:
            health = client.get("http://127.0.0.1:8728/api/health").raise_for_status().json()
        except httpx.TransportError:
            time.sleep(.1)
            continue
        if health.get("ok") and (Path(os.environ["SAIG28_DATA_DIR"]) / "runtime/sitecheckin.db").is_file():
            break
        time.sleep(.1)
    else:
        raise SystemExit("临时服务未在独立目录就绪")
PY
"$python_bin" -m pytest -q -p no:cacheprovider tests/e2e
