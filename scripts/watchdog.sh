#!/usr/bin/env bash
# 活动站看门狗：五分钟一次，只做「能不能用」的硬判断，异常写日志并在配了
# VIBE_ALERT_WEBHOOK 时推一条到群机器人（钉钉/飞书通用 json: {"text": "..."}）。
#
# 为什么不做 Grafana/Prometheus：活动只跑一个月，一台机器两个容器，
# 先要的是「挂了有人知道」，而不是一块看板。要曲线再接 HertzBeat。
#
# 检查项（任一不通过即视为异常）：
#   1. 首页 200 且是我们自己的 HTML（防上游 502/默认页）
#   2. API /market 能返回 JSON（防「页面还在、库连不上」）
#   3. 最新备份不超过 26 小时（防 cron 悄悄死掉）
#   4. 根分区使用率 < 88%（防磁盘写满把 postgres 写挂）
#
# 用法：bash scripts/watchdog.sh            # 手动跑一次
# 安装：见 deploy/README.md「看门狗」
set -uo pipefail

cd "$(dirname "$0")/.."
LOG="${LOG:-/var/log/vibe-watchdog.log}"
# 直连 web 容器：走宿主机 127.0.0.1 会被 esa 的 443 跳转吃掉，看不出静态站真实状态
WEB="${WEB:-http://172.17.0.1:8099/vibe/}"
API="${API:-http://172.17.0.1:4321/api/v1/events/vibe-2026/market}"
BACKUP_DIR="${BACKUP_DIR:-/srv/backups}"
MAX_BACKUP_AGE_H="${MAX_BACKUP_AGE_H:-26}"
MAX_DISK_PCT="${MAX_DISK_PCT:-88}"
HOOK="${VIBE_ALERT_WEBHOOK:-}"

problems=()
now=$(date '+%F %T')

# 1. 首页
code=$(curl -s -o /tmp/watchdog-home.html -w '%{http_code}' --max-time 8 "$WEB" || echo 000)
if [ "$code" != "200" ] || ! grep -q "Vibe" /tmp/watchdog-home.html 2>/dev/null; then
  problems+=("首页 $code")
fi

# 2. API
if ! curl -sf --max-time 8 "$API" | grep -q '"data"'; then
  problems+=("API 不通")
fi

# 3. 备份新鲜度
latest=$(ls -t "$BACKUP_DIR"/vibe-2*.sql.gz 2>/dev/null | head -1)
if [ -z "$latest" ]; then
  problems+=("没有备份文件")
else
  age_h=$(( ( $(date +%s) - $(stat -c %Y "$latest") ) / 3600 ))
  if [ "$age_h" -gt "$MAX_BACKUP_AGE_H" ]; then
    problems+=("备份 ${age_h}h 未更新")
  fi
fi

# 4. 磁盘
disk=$(df -P / | awk 'NR==2 {gsub("%","",$5); print $5}')
if [ "${disk:-0}" -gt "$MAX_DISK_PCT" ]; then
  problems+=("根分区 ${disk}%")
fi

if [ ${#problems[@]} -eq 0 ]; then
  # 正常也留一行，方便事后看「最后一次健康是什么时候」
  echo "$now OK disk=${disk}%" >> "$LOG"
  exit 0
fi

msg="【Vibe 活动站告警】$(IFS='、'; echo "${problems[*]}")"
echo "$now FAIL $msg" >> "$LOG"
if [ -n "$HOOK" ]; then
  curl -s --max-time 6 -H 'Content-Type: application/json' \
    -d "{\"text\":\"$msg\",\"msg_type\":\"text\"}" "$HOOK" >/dev/null || true
fi
exit 1
