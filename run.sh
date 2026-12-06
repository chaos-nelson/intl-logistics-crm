#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

HOST="${CRM_HOST:-127.0.0.1}"
PORT="${CRM_PORT:-8000}"
if [ -z "${PYTHON:-}" ] && [ -x ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
fi
PYTHON="${PYTHON:-python3}"

if ! "$PYTHON" -c "import openpyxl" >/dev/null 2>&1; then
  echo "缺少 openpyxl，正在安装依赖..."
  "$PYTHON" -m pip install -r requirements.txt
fi
exec "$PYTHON" app.py --host "$HOST" --port "$PORT" "$@"
