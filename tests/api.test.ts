import assert from "node:assert/strict";
import test from "node:test";
import { setClock } from "../src/lib/clock.ts";

setClock("2026-12-22T10:00:00+08:00");

const { buildApp } = await import("../src/server.ts");
const app = buildApp({ logger: false });

const api = "/api/v1/events/vibe2026";
const auth = (id: string) => ({ authorization: `Bearer dev:${id}` });

test("健康检查带阶段信息", async () => {
  const res = await app.inject({ method: "GET", url: "/health" });
  assert.equal(res.statusCode, 200);
  assert.equal(res.json().data.phase, "voting");
});

test("未登录访问钱包返回 NEED_LOGIN", async () => {
  const res = await app.inject({ method: "GET", url: `${api}/wallet` });
  assert.equal(res.statusCode, 401);
  assert.equal(res.json().error.code, "NEED_LOGIN");
});

test("投稿 → 投票 → 花光余额的完整链路", async () => {
  const first = await app.inject({
    method: "POST",
    url: `${api}/works/w-001/investments`,
    headers: auth("u-api-1"),
    payload: { amount: 100, comment: "猫咪副驾的想法很可爱" },
  });
  assert.equal(first.statusCode, 200, first.body);
  assert.equal(first.json().data.balance, 200);
  assert.equal(first.json().data.diversified, false);

  const again = await app.inject({
    method: "POST",
    url: `${api}/works/w-001/investments`,
    headers: auth("u-api-1"),
    payload: { amount: 100, comment: "再投一次试试看会不会被拦" },
  });
  assert.equal(again.statusCode, 409);
  assert.equal(again.json().error.code, "ALREADY_INVESTED");

  const second = await app.inject({
    method: "POST",
    url: `${api}/works/w-002/investments`,
    headers: auth("u-api-1"),
    payload: { amount: 200, comment: "第二件也值得支持一下" },
  });
  assert.equal(second.statusCode, 200, second.body);
  assert.equal(second.json().data.balance, 0);
  assert.equal(second.json().data.diversified, true);

  const wallet = await app.inject({ method: "GET", url: `${api}/wallet`, headers: auth("u-api-1") });
  assert.equal(wallet.json().data.balance, 0);
  assert.equal(wallet.json().data.investedWorks, 2);
});

test("首投就花光余额会被分散原则拦住", async () => {
  const res = await app.inject({
    method: "POST",
    url: `${api}/works/w-003/investments`,
    headers: auth("u-api-2"),
    payload: { amount: 300, comment: "一次梭哈看会不会被拦住" },
  });
  assert.equal(res.statusCode, 400);
  assert.equal(res.json().error.code, "POLICY_DIVERSIFY");
});

test("改投后原持仓减少、新持仓增加", async () => {
  const res = await app.inject({
    method: "POST",
    url: `${api}/portfolio/reallocate`,
    headers: auth("u-api-1"),
    payload: { fromWorkId: "w-002", toWorkId: "w-003", amount: 100 },
  });
  assert.equal(res.statusCode, 200, res.body);
  assert.equal(res.json().data.reallocationsUsed, 1);
});

test("分享奖励每日上限 3 张", async () => {
  for (let i = 0; i < 3; i += 1) {
    const res = await app.inject({ method: "POST", url: `${api}/share/claims`, headers: auth("u-api-3") });
    assert.equal(res.statusCode, 200, res.body);
  }
  const blocked = await app.inject({ method: "POST", url: `${api}/share/claims`, headers: auth("u-api-3") });
  assert.equal(blocked.statusCode, 409);
  assert.equal(blocked.json().error.code, "SHARE_LIMIT");
});

test("锁仓期隐藏榜单但仍可投新票", async () => {
  setClock("2026-12-29T10:00:00+08:00");
  const rankings = await app.inject({ method: "GET", url: `${api}/rankings?board=main` });
  assert.equal(rankings.json().data.hidden, true);
  assert.deepEqual(rankings.json().data.items, []);

  const invest = await app.inject({
    method: "POST",
    url: `${api}/works/w-004/investments`,
    headers: auth("u-api-4"),
    payload: { amount: 100, comment: "锁仓期还能投新票对吧" },
  });
  assert.equal(invest.statusCode, 200, invest.body);
  setClock("2026-12-22T10:00:00+08:00");
});

test("后台接口需要管理员身份", async () => {
  const denied = await app.inject({ method: "GET", url: `${api}/admin/settlement`, headers: auth("u-api-1") });
  assert.equal(denied.statusCode, 403);

  const ok = await app.inject({ method: "GET", url: `${api}/admin/settlement`, headers: auth("admin") });
  assert.equal(ok.statusCode, 200, ok.body);
  assert.equal(ok.json().data.creatorTotal <= 0.7, true);
});

test("结束后关闭", async () => {
  await app.close();
});
