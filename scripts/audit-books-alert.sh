#!/usr/bin/env bash
# 每日账目体检：只读，不改数据。发现「余额/持仓/票」对不上就把明细写日志、
# 推一条群消息（配了 VIBE_ALERT_WEBHOOK 时），让人当天就能查。
#
# 为什么单独一个脚本：脚本化的账目体检要「0 行 = 健康」，看门狗那套探活
# 只能证明服务活着，证明不了账是对的。这里把五条守恒压成一个 UNION 查询，
# 有任何一行输出就是有问题，退出码 1，方便再挂到别的巡检上。
#
# 用法：bash scripts/audit-books-alert.sh
# 细查：psql < scripts/audit-books.sql（带中文分节，给人看）
set -uo pipefail

cd "$(dirname "$0")/.."
LOG="${LOG:-/var/log/vibe-audit.log}"
HOOK="${VIBE_ALERT_WEBHOOK:-$(grep -E '^VIBE_ALERT_WEBHOOK=' .env 2>/dev/null | cut -d= -f2-)}"

SQL=$(cat <<'SQL'
with flows as (
  select uid, work_id,
         sum(case when delta > 0 and kind in ('vote','reallocate.in') then delta else 0 end) as money_in,
         sum(case when delta < 0 and kind in ('reallocate.out','reallocate.refund') then -delta else 0 end) as money_out,
         sum(case when kind = 'refund.exclude' then delta else 0 end) as refunded
  from event_wallet_ledger where work_id is not null group by uid, work_id
)
select '余额≠流水累加' as check, u.uid as ref, u.balance as value, coalesce(sum(l.delta),0) as expected
from event_users u left join event_wallet_ledger l on l.uid = u.uid
group by u.uid, u.balance having u.balance <> coalesce(sum(l.delta),0)
union all
select '持仓≠进出流水', h.account_id||'/'||h.work_id, h.amount,
       coalesce(f.money_in,0)-coalesce(f.money_out,0)-coalesce(f.refunded,0)
from event_holdings h left join flows f on f.uid=h.account_id and f.work_id=h.work_id
where h.amount <> coalesce(f.money_in,0)-coalesce(f.money_out,0)-coalesce(f.refunded,0)
union all
select '无来源持仓', h.account_id||'/'||h.work_id, h.amount, 0
from event_holdings h
where not exists (select 1 from event_wallet_ledger l where l.uid=h.account_id and l.work_id=h.work_id
                  and l.kind in ('vote','reallocate.in','reallocate.out','reallocate.refund','refund.exclude'))
union all
select '负数/非整百', uid, balance, 0 from event_users where balance < 0
union all
select '负数/非整百', account_id||'/'||work_id, amount, 0 from event_holdings where amount <= 0 or amount % 100 <> 0
union all
select '重复登录即领', uid, count(*), 1 from event_wallet_ledger
where kind = 'grant.initial' group by uid having count(*) > 1
SQL
)

out=$(printf '%s\n' "$SQL" | docker compose -f compose.yml exec -T db psql -U vibe -d vibe -P pager=off 2>&1)
status=$?
stamp=$(date '+%F %T')

if [ $status -ne 0 ]; then
  printf '%s\t体检跑不起来（psql 退出码 %s）\n%s\n' "$stamp" "$status" "$out" >>"$LOG"
  msg="Vibe 账目体检跑不起来：psql 退出码 $status，见 /var/log/vibe-audit.log"
elif printf '%s' "$out" | grep -qE '^\([1-9][0-9]* rows?\)'; then
  printf '%s\t发现问题：\n%s\n' "$stamp" "$out" >>"$LOG"
  msg="Vibe 账目体检发现问题（$(printf '%s' "$out" | grep -cE '^\([1-9][0-9]* rows?\)') 项），明细见服务器 /var/log/vibe-audit.log"
else
  printf '%s\tOK\n' "$stamp" >>"$LOG"
  exit 0
fi

if [ -n "$HOOK" ]; then
  curl -s -m 8 -H 'Content-Type: application/json' \
    -d "$(printf '{"msgtype":"text","text":{"content":"%s"}}' "$msg")" "$HOOK" >/dev/null || true
fi
echo "$msg"
exit 1
