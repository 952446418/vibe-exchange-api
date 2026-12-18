-- 账目体检：只读，不改任何数据。开盘后每天/每次改动后跑一遍：
--   docker compose -f compose.yml exec -T db psql -U vibe -d vibe < scripts/audit-books.sql
-- 任何一行有输出，就说明「余额 / 持仓 / 票」三者里有一条对不上，需要人工查。

\echo '== 1. 余额与流水累加不一致（每条都说明有一笔钱没记流水）=='
select u.uid, u.balance, coalesce(sum(l.delta), 0) as ledger_sum
from event_users u
left join event_wallet_ledger l on l.uid = u.uid
group by u.uid, u.balance
having u.balance <> coalesce(sum(l.delta), 0);

\echo '== 2. 持仓超过累计有效投资（钱从哪来的？）=='
select h.account_id, h.work_id, h.amount as holding,
       coalesce(sum(i.amount) filter (where i.status = 'valid'), 0) as valid_votes
from event_holdings h
left join event_investments i
  on i.account_id = h.account_id and i.work_id = h.work_id
group by h.account_id, h.work_id, h.amount
having h.amount > coalesce(sum(i.amount) filter (where i.status = 'valid'), 0);

\echo '== 3. 没有有效投资的孤儿持仓（应只在合并账号/历史数据里出现）=='
select h.account_id, h.work_id, h.amount
from event_holdings h
where not exists (
  select 1 from event_investments i
  where i.account_id = h.account_id and i.work_id = h.work_id and i.status = 'valid'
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
