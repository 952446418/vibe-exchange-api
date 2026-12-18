-- 账目体检：只读，不改任何数据。开盘后每天/每次改动后跑一遍：
--   docker compose -f compose.yml exec -T db psql -U vibe -d vibe < scripts/audit-books.sql
-- 任何一行有输出，就说明「余额 / 持仓 / 票」三者里有一条对不上，需要人工查。

\echo '== 1. 余额与流水累加不一致（每条都说明有一笔钱没记流水）=='
select u.uid, u.balance, coalesce(sum(l.delta), 0) as ledger_sum
from event_users u
left join event_wallet_ledger l on l.uid = u.uid
group by u.uid, u.balance
having u.balance <> coalesce(sum(l.delta), 0);

\echo '== 2. 持仓与「这条作品上进出的钱」不一致（按流水逐件对，能覆盖改投）=='
-- 改投只搬持仓、不新增投资记录，所以不能拿「持仓 ≤ 有效投资」去卡；
-- 真正该守恒的是：某件作品上的持仓 = 该作品上进的钱 - 出去的钱。
with flows as (
  select
    l.uid as account_id,
    l.work_id,
    sum(case when l.delta > 0 and l.kind in ('vote', 'reallocate.in') then l.delta else 0 end) as money_in,
    sum(case when l.delta < 0 and l.kind in ('reallocate.out', 'reallocate.refund') then -l.delta else 0 end) as money_out,
    sum(case when l.kind = 'refund.exclude' then l.delta else 0 end) as refunded
  from event_wallet_ledger l
  where l.work_id is not null
  group by l.uid, l.work_id
)
select h.account_id, h.work_id, h.amount as holding,
       coalesce(f.money_in, 0) - coalesce(f.money_out, 0) - coalesce(f.refunded, 0) as by_ledger
from event_holdings h
left join flows f on f.account_id = h.account_id and f.work_id = h.work_id
where h.amount <> coalesce(f.money_in, 0) - coalesce(f.money_out, 0) - coalesce(f.refunded, 0);

\echo '== 3. 完全没有流水来源的持仓（历史上手工塞进去的钱）=='
select h.account_id, h.work_id, h.amount
from event_holdings h
where not exists (
  select 1 from event_wallet_ledger l
  where l.uid = h.account_id and l.work_id = h.work_id
    and l.kind in ('vote', 'reallocate.in', 'reallocate.out', 'reallocate.refund', 'refund.exclude')
);

\echo '== 4. 负余额 / 负持仓 / 非整百持仓（口径是 1 张 = 100 元）=='
select 'balance<0' as kind, uid as ref, balance as value from event_users where balance < 0
union all
select 'holding<=0', account_id || '/' || work_id, amount from event_holdings where amount <= 0
union all
select 'holding%100<>0', account_id || '/' || work_id, amount from event_holdings where amount % 100 <> 0;

\echo '== 5. 一个账号多条「登录即领」（只应有一条）=='
select uid, count(*) as grants
from event_wallet_ledger where kind = 'grant.initial'
group by uid having count(*) > 1;

\echo '== 6. 全局守恒：余额 + 持仓 应等于 300×账号数 + 100×已领分享张数 =='
select
  (select coalesce(sum(balance), 0) from event_users) as total_balance,
  (select coalesce(sum(amount), 0) from event_holdings) as total_holdings,
  (select count(*) * 300 from event_users) as expected_grants,
  (select coalesce(count(*), 0) * 100 from event_share_claims) as expected_share,
  (select coalesce(sum(balance), 0) from event_users)
  + (select coalesce(sum(amount), 0) from event_holdings) as actual_total;

\echo '== 7. 有效票数前 10（对榜用，票数应等于该作品上尚未撤出的持仓）=='
select w.work_id, w.number, w.title,
       coalesce((select sum(i.amount) from event_investments i
                 where i.work_id = w.work_id and i.status = 'valid'), 0) as valid_votes,
       coalesce((select sum(h.amount) from event_holdings h
                 where h.work_id = w.work_id), 0) as holding_votes
from event_works w
where w.status = 'listed'
order by valid_votes desc
limit 10;
