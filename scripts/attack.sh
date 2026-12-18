#!/usr/bin/env bash
# 攻击演练：起一个投票期的临时实例（SQLite + 内存限流），然后照刷子的打法打一遍。
#
# 为什么不在生产打：生产 phase=before_open，写接口全关；而且演练会开一堆号、刷一堆票，
# 只能在一次性库里跑。生产只跑只读的体检（见 scripts/attack.sh --probe）。
#
# 用法：
#   scripts/attack.sh            # 本地临时实例 + 全量攻击
#   PORT=4413 scripts/attack.sh  # 换端口
set -euo pipefail

cd "$(dirname "$0")/.."
ROOT="$(pwd)"
PY="${PY:-python3}"
PORT="${PORT:-4412}"

export VIBE_STORE="${VIBE_STORE:-sql}"
export DATABASE_URL="${DATABASE_URL:-sqlite+pysqlite:///$ROOT/var/attack.db}"
export VIBE_CLOCK="${VIBE_CLOCK:-2026-12-22T10:00:00+08:00}"
export VIBE_ENV="${VIBE_ENV:-dev}"
export VIBE_ALLOW_DEV_TOKENS="${VIBE_ALLOW_DEV_TOKENS:-0}"
export VIBE_SNAPSHOT_ENABLED=0
export RATE_LIMIT_BACKEND=memory
# 生产是 nginx 反代：必须让应用按「信任代理 + 只看 X-Real-IP」的方式取真实 IP，
# 否则演练里伪造 XFF 的用例测的不是线上行为。
export VIBE_TRUST_PROXY=1
export VIBE_ADMIN_SECRET="${VIBE_ADMIN_SECRET:-attack-secret}"
export VIBE_AUTOFUSE="${VIBE_AUTOFUSE:-0}"

mkdir -p "$ROOT/var"
rm -f "$ROOT/var/attack.db"

echo "攻击靶机：port=$PORT clock=$VIBE_CLOCK db=$DATABASE_URL"
"$PY" api/scripts/prestart.py >/dev/null
( cd api && exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning ) \
  >"$ROOT/var/attack-server.log" 2>&1 &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true' EXIT

for _ in $(seq 1 40); do
  if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then break; fi
  sleep 0.5
done

set +e
BASE_URL="http://127.0.0.1:$PORT" VIBE_ADMIN_SECRET="$VIBE_ADMIN_SECRET" "$PY" scripts/attack.py
CODE=$?
set -e
echo "（靶机日志：var/attack-server.log）"
exit "$CODE"
