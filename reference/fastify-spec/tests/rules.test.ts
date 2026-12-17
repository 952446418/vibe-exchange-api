import assert from "node:assert/strict";
import test from "node:test";
import { eventConfig } from "../src/config.ts";
import { AppError } from "../src/errors.ts";
import { assertComment, assertInvest, assertReallocate } from "../src/lib/rules.ts";
import type { Account, Work } from "../src/types.ts";

const account = (over: Partial<Account> = {}): Account => ({
  accountId: "u1",
  nickname: "投资人",
  avatarUrl: null,
  balance: 300,
  reallocationsUsed: 0,
  createdAt: "2026-12-21T00:00:00.000Z",
  ...over,
});

const work = (over: Partial<Work> = {}): Work => ({
  workId: "w-1",
  number: "VIBE-001",
  title: "猫猫驾驶舱",
  description: "",
  category: "AI 游戏",
  coverUrl: null,
  demoUrl: "https://example.com",
  videoUrl: null,
  tokenPay: false,
  author: "阿木",
  authorId: "creator-1",
  avatarUrl: null,
  status: "listed",
  createdAt: "2026-12-21T00:00:00.000Z",
  ...over,
});

const VOTING = new Date("2026-12-22T10:00:00+08:00");
const LOCKED = new Date("2026-12-29T10:00:00+08:00");

const base = {
  account: account(),
  work: work(),
  amount: 100,
  comment: "这个作品真的很有意思",
  distinctHoldings: 0,
  now: VOTING,
  oncePerWork: true,
  alreadyInvested: false,
};

const code = (fn: () => void) => {
  try {
    fn();
    return "ok";
  } catch (error) {
    return error instanceof AppError ? error.code : "unknown";
  }
};

test("评语去空白后不足 8 字被拒", () => {
  assert.equal(code(() => assertComment("  好 看 ")), "COMMENT_TOO_SHORT");
  assert.equal(code(() => assertComment("这个作品真的很好看")), "ok");
});

test("金额必须是 100 的整数倍且不超余额", () => {
  assert.equal(code(() => assertInvest({ ...base, amount: 150 })), "INVALID_ARGUMENT");
  assert.equal(code(() => assertInvest({ ...base, amount: 400 })), "INSUFFICIENT_BALANCE");
  assert.equal(code(() => assertInvest({ ...base, amount: 100 })), "ok");
});

test("不能给自己作品投票", () => {
  assert.equal(
    code(() => assertInvest({ ...base, work: work({ authorId: "u1" }) })),
    "FORBIDDEN",
  );
});

test("余额花到 0 前必须投过 2 件不同作品", () => {
  // 首投就花光 300：只持 1 件，拦截
  assert.equal(
    code(() => assertInvest({ ...base, amount: 300, account: account({ balance: 300 }) })),
    "POLICY_DIVERSIFY",
  );
  // 已持有 1 件，再投 200 花光：共 2 件，放行
  assert.equal(
    code(() =>
      assertInvest({ ...base, amount: 200, distinctHoldings: 1, account: account({ balance: 200 }) }),
    ),
    "ok",
  );
});

test("同一作品重复投票默认被拒", () => {
  assert.equal(code(() => assertInvest({ ...base, alreadyInvested: true })), "ALREADY_INVESTED");
});

test("开盘前与收盘后拒绝投票", () => {
  assert.equal(
    code(() => assertInvest({ ...base, now: new Date("2026-12-20T10:00:00+08:00") })),
    "EVENT_NOT_OPEN",
  );
  assert.equal(
    code(() => assertInvest({ ...base, now: new Date("2026-12-31T10:00:00+08:00") })),
    "EVENT_CLOSED",
  );
  // 锁仓期仍可投新票
  assert.equal(code(() => assertInvest({ ...base, now: LOCKED })), "ok");
});

test("改投：锁仓、次数上限、金额校验", () => {
  const reallocate = (over: Record<string, unknown> = {}) =>
    assertReallocate({
      account: account(),
      fromWorkId: "w-1",
      toWorkId: "w-2",
      amount: 100,
      fromAmount: 200,
      toWork: work({ workId: "w-2" }),
      now: VOTING,
      ...over,
    });

  assert.equal(code(() => reallocate()), "ok");
  assert.equal(code(() => reallocate({ now: LOCKED })), "REALLOCATE_LOCKED");
  assert.equal(
    code(() => reallocate({ account: account({ reallocationsUsed: eventConfig.reallocationLimit }) })),
    "REALLOCATE_EXHAUSTED",
  );
  assert.equal(code(() => reallocate({ amount: 300 })), "INVALID_ARGUMENT");
  assert.equal(code(() => reallocate({ toWorkId: "w-1" })), "INVALID_ARGUMENT");
  assert.equal(
    code(() => reallocate({ toWork: work({ workId: "w-2", authorId: "u1" }) })),
    "FORBIDDEN",
  );
});
