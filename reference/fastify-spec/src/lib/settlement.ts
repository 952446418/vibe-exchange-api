// 收盘结算口径（12.14 会议结论）：
//   创作者池 = 总池 70%，Top1–5 权重 25/15/12/10/8 %
//   投资人池 = 总池 30%，Top1–5 名次子池 40/30/15/10/5 %，子池内按个人对该作品有效票数占比分配
// 奖金总额与发放方式待合作方确认，因此本模块只输出「占总池比例」，不出现金额。

export const CREATOR_WEIGHTS = [0.25, 0.15, 0.12, 0.1, 0.08] as const;
export const INVESTOR_WEIGHTS = [0.4, 0.3, 0.15, 0.1, 0.05] as const;
export const CREATOR_POOL_SHARE = 0.7;
export const INVESTOR_POOL_SHARE = 0.3;

export interface RankedWork {
  workId: string;
  votes: number;
}

export interface HoldingRow {
  accountId: string;
  workId: string;
  amount: number;
}

export interface SettlementInput {
  /** 有效票数（已剔除异常票） */
  works: RankedWork[];
  holdings: HoldingRow[];
}

export interface CreatorAward {
  workId: string;
  rank: number;
  votes: number;
  /** 占总奖金池比例 */
  share: number;
}

export interface InvestorAward {
  accountId: string;
  /** 占总奖金池比例 */
  share: number;
  /** 命中的名次与其在本名次子池内的占比，便于申诉与对账 */
  hits: Array<{ rank: number; workId: string; amount: number; subShare: number }>;
}

export interface SettlementResult {
  ranked: Array<{ rank: number; workId: string; votes: number }>;
  creators: CreatorAward[];
  investors: InvestorAward[];
  /** 校验用：应为 0.7 */
  creatorTotal: number;
  /** 校验用：应为 0.3（无人持有 Top5 作品时为 0，剩余奖金按合作方口径处理） */
  investorTotal: number;
}

/**
 * 同分规则未定，暂按「票数降序、workId 升序」稳定排序，接入前需产品确认。
 */
export function computeSettlement(input: SettlementInput): SettlementResult {
  const ranked = [...input.works]
    .filter((w) => w.votes > 0)
    .sort((a, b) => (b.votes - a.votes) || a.workId.localeCompare(b.workId))
    .slice(0, 5)
    .map((w, index) => ({ rank: index + 1, workId: w.workId, votes: w.votes }));

  // 25+15+12+10+8 = 70，权重本身就是「占总奖金池」的百分比，不再乘 0.7
  const creators: CreatorAward[] = ranked.map((row, index) => ({
    workId: row.workId,
    rank: row.rank,
    votes: row.votes,
    share: CREATOR_WEIGHTS[index] ?? 0,
  }));

  const investorMap = new Map<string, InvestorAward>();

  ranked.forEach((row, index) => {
    const subPool = INVESTOR_POOL_SHARE * (INVESTOR_WEIGHTS[index] ?? 0);
    const rows = input.holdings.filter((h) => h.workId === row.workId && h.amount > 0);
    const totalAmount = rows.reduce((sum, h) => sum + h.amount, 0);
    if (!totalAmount) return;
    for (const h of rows) {
      const subShare = h.amount / totalAmount;
      const current = investorMap.get(h.accountId) ?? {
        accountId: h.accountId,
        share: 0,
        hits: [],
      };
      current.share += subPool * subShare;
      current.hits.push({ rank: row.rank, workId: row.workId, amount: h.amount, subShare });
      investorMap.set(h.accountId, current);
    }
  });

  const investors = [...investorMap.values()].sort((a, b) => b.share - a.share);

  return {
    ranked,
    creators,
    investors,
    creatorTotal: round6(creators.reduce((s, c) => s + c.share, 0)),
    investorTotal: round6(investors.reduce((s, i) => s + i.share, 0)),
  };
}

function round6(n: number): number {
  return Math.round(n * 1e6) / 1e6;
}

/** 奖金总额确定后，用比例换金额（单位：元），保留 2 位 */
export function splitAmount(share: number, totalPool: number): number {
  return Math.round(share * totalPool * 100) / 100;
}
