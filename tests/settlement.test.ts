import assert from "node:assert/strict";
import test from "node:test";
import { computeSettlement, splitAmount } from "../src/lib/settlement.ts";

test("创作者拿 70%、投资人拿 30%，且总和守住", () => {
  const result = computeSettlement({
    works: [
      { workId: "a", votes: 500 },
      { workId: "b", votes: 400 },
      { workId: "c", votes: 300 },
      { workId: "d", votes: 200 },
      { workId: "e", votes: 100 },
      { workId: "f", votes: 50 },
    ],
    holdings: [
      { accountId: "u1", workId: "a", amount: 300 },
      { accountId: "u2", workId: "a", amount: 200 },
      { accountId: "u3", workId: "b", amount: 400 },
      { accountId: "u4", workId: "c", amount: 300 },
      { accountId: "u5", workId: "d", amount: 200 },
      { accountId: "u6", workId: "e", amount: 100 },
    ],
  });

  assert.equal(result.ranked.length, 5);
  assert.equal(result.creatorTotal, 0.7);
  assert.equal(result.investorTotal, 0.3);

  // Top1 创作者占总池 25%
  assert.equal(result.creators[0]?.workId, "a");
  assert.equal(result.creators[0]?.share, 0.25);
  // Top1 投资人子池 40% × 30% = 12%，按 a 作品内 300/500 与 200/500 分
  const u1 = result.investors.find((i) => i.accountId === "u1");
  const u2 = result.investors.find((i) => i.accountId === "u2");
  assert.ok(u1 && u2);
  assert.equal(Number(u1.share.toFixed(6)), 0.072);
  assert.equal(Number(u2.share.toFixed(6)), 0.048);
});

test("同票时按 workId 升序稳定排序（口径待产品确认）", () => {
  const result = computeSettlement({
    works: [
      { workId: "z", votes: 100 },
      { workId: "a", votes: 100 },
    ],
    holdings: [{ accountId: "u1", workId: "a", amount: 100 }],
  });
  assert.deepEqual(
    result.ranked.map((r) => r.workId),
    ["a", "z"],
  );
});

test("无有效票时不产生任何份额", () => {
  const result = computeSettlement({ works: [{ workId: "a", votes: 0 }], holdings: [] });
  assert.equal(result.creators.length, 0);
  assert.equal(result.investorTotal, 0);
});

test("奖金总额确定后按比例换金额", () => {
  assert.equal(splitAmount(0.25, 100000), 25000);
  assert.equal(splitAmount(0.072, 100000), 7200);
});
