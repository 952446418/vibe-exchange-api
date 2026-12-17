export type WorkStatus = "pending" | "listed" | "rejected" | "halted";

export interface Work {
  workId: string;
  number: string;
  title: string;
  description: string;
  category: string;
  coverUrl: string | null;
  demoUrl: string;
  videoUrl: string | null;
  tokenPay: boolean;
  author: string;
  authorId: string;
  avatarUrl: string | null;
  status: WorkStatus;
  /** 审核驳回原因，只在作者与后台可见 */
  rejectReason?: string | null;
  createdAt: string;
  /** 风险停牌：命中异动熔断后暂停注资入口 */
  haltedReason?: string | null;
}

export interface Account {
  /** 主站账号 id（web_accounts.id 或 users.openid），活动侧只存引用 */
  accountId: string;
  nickname: string;
  avatarUrl: string | null;
  /** 百元大钞余额，单位：元（1 张 = 100 元 = 100 票） */
  balance: number;
  reallocationsUsed: number;
  createdAt: string;
}

export type InvestmentStatus = "valid" | "excluded";

export interface Investment {
  investmentId: string;
  accountId: string;
  workId: string;
  /** 单位元，必须是 100 的整数倍 */
  amount: number;
  comment: string;
  status: InvestmentStatus;
  createdAt: string;
  /** 风控剔除原因 */
  excludedReason?: string | null;
  /** 客户端幂等键 */
  idempotencyKey?: string | null;
}

export interface Review {
  reviewId: string;
  accountId: string;
  workId: string;
  comment: string;
  status: "published" | "hidden";
  createdAt: string;
}

export interface FeedItem {
  workId: string;
  title: string;
  number: string;
  nickname: string;
  avatarUrl: string | null;
  createdAt: string;
}

export interface ShareClaim {
  accountId: string;
  /** 自然日，北京时间 YYYY-MM-DD */
  day: string;
  notes: number;
  createdAt: string;
}
