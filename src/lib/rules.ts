// 纯规则校验，不碰存储，便于单测与前端联调时对照。
import { eventConfig, phaseAt } from "../config.ts";
import { AppError, err } from "../errors.ts";
import type { Account, Work } from "../types.ts";

export function commentChars(comment: string): number {
  return Array.from(String(comment ?? "").replace(/\s/g, "")).length;
}

export function assertComment(comment: string, min = eventConfig.minCommentChars): void {
  const n = commentChars(comment);
  if (n < min) throw err.invalid(`评语至少 ${min} 字，现在是 ${n} 字`, "COMMENT_TOO_SHORT");
}

export function assertNoteAmount(amount: number, balance: number): void {
  if (!Number.isInteger(amount) || amount <= 0) throw err.invalid("票数必须是正整数");
  if (amount % eventConfig.noteValue !== 0) {
    throw err.invalid(`每次投票以 1 张为单位，金额必须是 ${eventConfig.noteValue} 的整数倍`);
  }
  if (amount > balance) throw err.invalid("百元大钞余额不足", "INSUFFICIENT_BALANCE");
}

export interface InvestContext {
  account: Account;
  work: Work;
  amount: number;
  comment: string;
  /** 已持有的不同作品数 */
  distinctHoldings: number;
  now: Date;
  /** 是否允许对同一作品重复投票（口径待确认，默认关闭） */
  oncePerWork: boolean;
  alreadyInvested: boolean;
}

export function assertInvest(ctx: InvestContext): void {
  const { account, work, amount, comment, distinctHoldings, now } = ctx;

  const phase = phaseAt(now);
  if (phase === "before_open") throw err.conflict("活动还没开盘", "EVENT_NOT_OPEN");
  if (phase === "closed") throw err.closed("本期活动已结束，12 月 31 日揭晓结果");

  if (work.status === "halted") throw err.conflict("该作品异动停牌复核中，暂停注资", "WORK_HALTED");
  if (work.status !== "listed") throw err.invalid("该作品未上架", "WORK_NOT_LISTED");
  if (work.authorId === account.accountId) throw err.forbidden("不能给自己的作品注资");

  assertNoteAmount(amount, account.balance);
  assertComment(comment);

  if (ctx.oncePerWork && ctx.alreadyInvested) {
    throw err.conflict("同一件作品只能投一次，想调整请用改投", "ALREADY_INVESTED");
  }

  // 余额将花到 0 时，必须累计持有 ≥2 件不同作品（本次计入）
  if (amount === account.balance) {
    const projected = distinctHoldings + (ctx.alreadyInvested ? 0 : 1);
    if (projected < 2) {
      throw err.invalid("余额花到 0 前，至少要支持 2 件不同作品", "POLICY_DIVERSIFY");
    }
  }
}

export interface ReallocateContext {
  account: Account;
  fromWorkId: string;
  toWorkId: string | null;
  amount: number;
  fromAmount: number;
  toWork: Work | null;
  now: Date;
}

export function assertReallocate(ctx: ReallocateContext): void {
  const { account, fromWorkId, toWorkId, amount, fromAmount, toWork, now } = ctx;

  if (phaseAt(now) !== "voting") throw new AppError("REALLOCATE_LOCKED", "12 月 28 日起已锁仓，不能再改投", 409);
  if (account.reallocationsUsed >= eventConfig.reallocationLimit) {
    throw err.conflict(`改投次数已用完（上限 ${eventConfig.reallocationLimit} 次）`, "REALLOCATE_EXHAUSTED");
  }
  if (fromAmount <= 0) throw err.invalid("这件作品没有可改投的持仓");
  if (!Number.isInteger(amount) || amount <= 0 || amount % eventConfig.noteValue !== 0) {
    throw err.invalid(`改投金额必须是 ${eventConfig.noteValue} 的整数倍`);
  }
  if (amount > fromAmount) throw err.invalid("改投金额超过该作品持仓");
  if (toWorkId === fromWorkId) throw err.invalid("请选择另一件作品");
  if (toWorkId) {
    if (!toWork || toWork.status !== "listed") throw err.invalid("目标作品未上架", "WORK_NOT_LISTED");
    if (toWork.authorId === account.accountId) throw err.forbidden("不能改投到自己的作品");
  }
}

/** 改投归还余额时，仍要守住「只有 1 件作品时不能把余额腾空」的分批原则 */
export function assertRefundKeepsDiversification(distinctHoldings: number): void {
  if (distinctHoldings < 2) {
    throw err.invalid("只持有 1 件作品时，改投不能退回余额", "POLICY_DIVERSIFY");
  }
}
