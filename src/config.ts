// 活动规则与时间口径。数值来源：《2026 Vibe 年度小赏｜开发拆解》12.14 会议结论。
// 所有时间按北京时间（UTC+8）理解，服务器时区无关。

export const EVENT_ID = "vibe2026";

export const eventConfig = {
  eventId: EVENT_ID,
  /** 初始发钞：登录即领 3 张 */
  initialNotes: 3,
  /** 每张固定 100 票，不可提现 */
  noteValue: 100,
  /** 每自然日分享拉新最多额外 +3 张 */
  shareDailyBonusLimit: 3,
  /** 每位创作者最多挂牌 3 件 */
  maxWorksPerCreator: 3,
  /** 评语至少 8 字（去空白后计） */
  minCommentChars: 8,
  /** 改投上限 */
  reallocationLimit: 3,

  /** 时间口径 */
  opensAt: "2026-12-21T00:00:00+08:00",
  /** 12/28 起锁仓：禁止改投，仍可投新票 */
  reallocateUntil: "2026-12-28T00:00:00+08:00",
  /** 12/30 24:00 截止，未投出的钞票作废 */
  closeAt: "2026-12-31T00:00:00+08:00",
  /** 12/31 收盘结算放榜 */
  awardsAt: "2026-12-31T20:00:00+08:00",
} as const;

export type Phase = "before_open" | "voting" | "locked" | "closed";

const t = (iso: string) => Date.parse(iso);

export function phaseAt(now: Date): Phase {
  const ts = now.getTime();
  if (ts < t(eventConfig.opensAt)) return "before_open";
  if (ts < t(eventConfig.reallocateUntil)) return "voting";
  if (ts < t(eventConfig.closeAt)) return "locked";
  return "closed";
}

/** 榜单在 12/28–12/30 隐藏排名，12/31 起才公开 */
export function rankingsHiddenAt(now: Date): boolean {
  const ts = now.getTime();
  return ts >= t(eventConfig.reallocateUntil) && ts < t(eventConfig.awardsAt);
}

/** 运行期开关，运营后台 PATCH /admin/event 可改 */
export const runtimeFlags = {
  /** 开盘开关：关掉后所有写操作返回 EVENT_CLOSED，用于演练/熔断 */
  tradingEnabled: true,
  /** 收盘名单是否已发布 */
  awardsPublished: false,
  /** 首页大盘一句话快讯 */
  headline: "挂牌大厅开放中，年度榜单将在 12 月 31 日揭晓。",
  /** 今日潜力股 / 运营文案 */
  pickOfTheDay: "",
};
