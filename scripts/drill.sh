#!/usr/bin/env bash
# 本地全链路演练：起一个临时实例（SQLite + 可拨时钟），跑 scripts/drill.py，然后收摊。
#
# 为什么不在生产机上直接跑：生产 phase=before_open（12/21 才开盘），写接口全关，
# 演练必须用 VIBE_CLOCK 把时钟拨到投票期。所以这里起的是本地临时实例，不碰线上库。
#
# 用法：
#   scripts/drill.sh                       # 默认投票期
#   VIBE_CLOCK=2026-12-29T13:00:00+08:00 scripts/drill.sh   # 锁仓期
#   PY=/tmp/vibe-venv/bin/python scripts/drill.sh
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY="${PY:-python3}"
PORT="${PORT:-4411}"
export VIBE_STORE="${VIBE_STORE:-sql}"
export DATABASE_URL="${DATABASE_URL:-sqlite+pysqlite:///$ROOT/var/drill.db}"
export VIBE_CLOCK="${VIBE_CLOCK:-2026-12-22T10:00:00+08:00}"
export VIBE_ALLOW_DEV_TOKENS="${VIBE_ALLOW_DEV_TOKENS:-1}"
export VIBE_SNAPSHOT_ENABLED="${VIBE_SNAPSHOT_ENABLED:-0}"
export VIBE_ENV="${VIBE_ENV:-dev}"
export RATE_LIMIT_BACKEND="${RATE_LIMIT_BACKEND:-memory}"

mkdir -p "$ROOT/var"
rm -f "$ROOT/var/drill.db"

SERVER_LOG="$ROOT/var/drill-server.log"
echo "启动演练实例：port=$PORT clock=$VIBE_CLOCK db=$DATABASE_URL"
# 建表 + 灌 12 件种子（SQL 存储下 app 启动本身不建表，线上靠 compose 的 prestart）
"$PY" api/scripts/prestart.py
# 日志必须落文件：若让 uvicorn 继承本脚本的 stdout，外层一 pipe（如 | tail）就会一直挂着
( cd api && exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning ) >"$SERVER_LOG" 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then break; fi
  sleep 0.5
done

BASE_URL="http://127.0.0.1:$PORT" "$PY" scripts/drill.py
