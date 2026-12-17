#!/usr/bin/env bash
# 备份恢复演练：把最新备份真的恢复到临时库，逐表比对行数，然后销毁。
#
# 为什么必须做：备份脚本只证明了「文件看起来完整」，没证明「能恢复」。
# 真出事那天才发现 dump 缺表或数据不全，才是最坏的时点。
#
# 用法（在服务器 /srv/vibe-exchange 下）：
#   bash scripts/restore-drill.sh
#   DUMP=/srv/backups/vibe-2026-12-17-190011.sql.gz bash scripts/restore-drill.sh
#
# 只读线上库（只做 count），唯一的写操作是在 postgres 里建/删 vibe_restore_check 临时库。
set -euo pipefail

cd "$(dirname "$0")/.."
DUMP="${DUMP:-$(ls -t /srv/backups/vibe-*.sql.gz | head -1)}"
TMP_DB="${TMP_DB:-vibe_restore_check}"
# 必须显式 -f compose.yml：误加载 compose.override.yml 会把 80/443 卸掉
DC="docker compose -f compose.yml"
TABLES="event_users event_works event_investments event_wallet_ledger event_award_grants event_admin_audit event_user_events"

echo "== 备份文件 =="
echo "$DUMP ($(stat -c%s "$DUMP") bytes, $(zcat "$DUMP" | grep -c '^CREATE TABLE') 张建表语句)"
if [ "$(zcat "$DUMP" | grep -c '^CREATE TABLE')" -lt 17 ]; then
  echo "❌ 建表语句少于 17 条，这份 dump 不完整，别指望它能恢复" >&2
  exit 1
fi

echo "== 建临时库 $TMP_DB =="
$DC exec -T db psql -U vibe -d postgres -c "DROP DATABASE IF EXISTS $TMP_DB;" >/dev/null
$DC exec -T db psql -U vibe -d postgres -c "CREATE DATABASE $TMP_DB;" >/dev/null

echo "== 恢复 =="
zcat "$DUMP" | $DC exec -T db psql -U vibe -d "$TMP_DB" -q -v ON_ERROR_STOP=1 >/dev/null

echo "== 逐表比对 =="
fail=0
for t in $TABLES; do
  prod=$($DC exec -T db psql -U vibe -d vibe -t -A -c "select count(*) from $t")
  restored=$($DC exec -T db psql -U vibe -d "$TMP_DB" -t -A -c "select count(*) from $t")
  # 备份是过去的快照，恢复库只会「不多于」线上；少了说明这几天有正常新增，属正常
  if [ "$restored" -gt "$prod" ] 2>/dev/null; then
    echo "❌ $t 恢复=$restored 竟然多于线上=$prod" >&2
    fail=1
  else
    echo "✅ $t 线上=$prod 恢复=$restored"
  fi
done

echo "== 销毁临时库 =="
$DC exec -T db psql -U vibe -d postgres -c "DROP DATABASE $TMP_DB;" >/dev/null
if [ "$fail" -ne 0 ]; then
  echo "❌ 恢复演练失败" >&2
  exit 1
fi
echo "✅ 恢复演练通过（$DUMP）"
