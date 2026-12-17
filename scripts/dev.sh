#!/usr/bin/env bash
# 一条命令起前后端：api 在 4317，web 在 4318。
# 用法：bash scripts/dev.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-$ROOT/api/.venv/bin/python}"

if [ ! -x "$PYTHON" ]; then
  echo "找不到后端虚拟环境：$PYTHON"
  echo "先执行：cd api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

echo "→ api  http://127.0.0.1:4317  (ctrl+c 结束)"
(cd "$ROOT/api" && exec "$PYTHON" -m uvicorn app.main:app --port 4317 --reload) &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT INT TERM

sleep 1
echo "→ web  http://127.0.0.1:4318"
cd "$ROOT/web" && npm run dev
