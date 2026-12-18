#!/usr/bin/env bash
# 每日备份活动库（vibe）到 /srv/backups，保留 7 天。
#
# 为什么不用 pg_dump 直连：库只在 compose 网络里，宿主机没有 5432 端口，
# 所以走 `docker compose exec -T db pg_dump`。管道出错必须能被 set -o pipefail 抓到，
# 否则会生成一个 0 字节的 .gz 还显示成功——这种备份在真出事时等于没有。
set -euo pipefail

cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-/srv/backups}"
KEEP_DAYS="${KEEP_DAYS:-7}"
MIN_TABLES="${MIN_TABLES:-10}"

mkdir -p "$BACKUP_DIR"
stamp="$(date +%F-%H%M%S)"
target="$BACKUP_DIR/vibe-$stamp.sql.gz"

set -o pipefail
docker compose exec -T db pg_dump -U vibe -d vibe --no-owner --no-privileges | gzip >"$target"

# 体积不能当健康指标（活动没开始时库里只有 12 件种子，压缩后才 5KB），
# 所以数「建表语句」：正常应该有 17 张表（门槛取 10，留出加表/迁移期的余量）。少一张就说明这次 dump 是残的。
size=$(wc -c <"$target" | tr -d ' ')
tables=$(zcat "$target" | grep -c "^CREATE TABLE" || true)
if [ "$size" -lt 1024 ] || [ "$tables" -lt "$MIN_TABLES" ]; then
  echo "$(date '+%F %T') 备份异常：$target ${size}B / ${tables} 张表，可能 dump 失败" >&2
  rm -f "$target"
  exit 1
fi

echo "$(date '+%F %T') 备份完成 $target ${size}B / ${tables} 张表"
find "$BACKUP_DIR" -name 'vibe-2*.sql.gz' -mtime +"$KEEP_DAYS" -print -delete
