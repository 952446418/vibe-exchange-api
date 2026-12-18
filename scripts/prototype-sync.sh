#!/usr/bin/env bash
# 看一眼原型仓（linkgen-site）有没有新东西，只出报告，不动代码。
#
#   bash scripts/prototype-sync.sh              # 看有没有更新
#   bash scripts/prototype-sync.sh --ack        # 看完了，把当前 commit 记成基线
#
# 为什么不是 git merge：原型仓是 CloudBase 云函数 + 静态站，我们是 FastAPI + Postgres，
# 两套运行时。真正需要同步的是「接口口径与字段形态」，落到 docs/原型仓同步-*.md。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROTOTYPE_DIR="${PROTOTYPE_DIR:-$HOME/Documents/GitHub/linkgen-site}"
MARKER="$ROOT/.prototype-sync"
BRANCH="${PROTOTYPE_BRANCH:-main}"

# 只有这些目录/文件的改动值得人看，其余（site/ 静态页、docs/）忽略
WATCH=(
  cloudfunctions/lgSSO
  cloudfunctions/webAuth
  cloudfunctions/listWorks
  cloudfunctions/getWork
  cloudfunctions/likeWork
  cloudfunctions/listPublishedEvents
  cloudfunctions/submitWork
  cloudfunctions/manageWork
  vibe-kit
)

if [ ! -d "$PROTOTYPE_DIR/.git" ]; then
  echo "找不到原型仓：$PROTOTYPE_DIR" >&2
  echo "用 PROTOTYPE_DIR=/path/to/linkgen-site 指定，或先 git clone git@github.com:Debra2559/linkgen-site.git" >&2
  exit 1
fi

echo "原型仓：$PROTOTYPE_DIR"
git -C "$PROTOTYPE_DIR" fetch --quiet origin "$BRANCH"
TIP="$(git -C "$PROTOTYPE_DIR" rev-parse "origin/$BRANCH")"
echo "远端 ${BRANCH}：${TIP:0:7} $(git -C "$PROTOTYPE_DIR" log -1 --format=%s "$TIP")"

if [ "${1:-}" = "--ack" ]; then
  printf '%s\n' "$TIP" > "$MARKER"
  echo "已把 ${TIP:0:7} 记为同步基线（$MARKER）"
  exit 0
fi

if [ -f "$MARKER" ]; then
  BASE="$(tr -d '[:space:]' < "$MARKER")"
  if ! git -C "$PROTOTYPE_DIR" cat-file -e "$BASE^{commit}" 2>/dev/null; then
    echo "基线 $BASE 在原型仓里找不到了（可能被 force push），按最近 10 个提交看" >&2
    BASE="$(git -C "$PROTOTYPE_DIR" rev-parse "$TIP~10" 2>/dev/null || echo "$TIP")"
  fi
else
  echo "还没记录基线，先看最近 10 个提交；看完用 --ack 记下来"
  BASE="$(git -C "$PROTOTYPE_DIR" rev-parse "$TIP~10" 2>/dev/null || echo "$TIP")"
fi

if [ "$BASE" = "$TIP" ]; then
  echo "没有新提交，跟 $(echo "$BASE" | cut -c1-7) 一样"
  exit 0
fi

echo
echo "== 新提交（${BASE:0:7}..${TIP:0:7}）=="
git -C "$PROTOTYPE_DIR" log --oneline --no-decorate "$BASE..$TIP"

echo
echo "== 改动文件 =="
git -C "$PROTOTYPE_DIR" diff --stat "$BASE" "$TIP" | tail -40

NEED_EYES=0
for path in "${WATCH[@]}"; do
  if ! git -C "$PROTOTYPE_DIR" diff --quiet "$BASE" "$TIP" -- "$path"; then
    NEED_EYES=1
    echo
    echo "== 需要人看：$path =="
    git -C "$PROTOTYPE_DIR" diff --stat "$BASE" "$TIP" -- "$path" | tail -10
  fi
done

echo
if [ "$NEED_EYES" = 1 ]; then
  echo "以上目录有改动：先把口径差异写进 docs/原型仓同步-<日期>.md，再 --ack"
else
  echo "改的都是不关心的目录（静态站/文档），可以直接 --ack"
fi
