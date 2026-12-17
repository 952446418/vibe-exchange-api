import type { FastifyInstance, FastifyRequest } from "fastify";
import { eventConfig, phaseAt, rankingsHiddenAt, runtimeFlags } from "../config.ts";
import { err } from "../errors.ts";
import {
  assertComment,
  assertInvest,
  assertReallocate,
  assertRefundKeepsDiversification,
} from "../lib/rules.ts";
import { now } from "../lib/clock.ts";
import { computeSettlement } from "../lib/settlement.ts";
import { categories, store } from "../store/index.ts";
import type { Account, Work } from "../types.ts";

const API = "/api/v1/events/:eventId";

/** 阶段 0 身份：只认 mock token，格式 `Bearer dev:<accountId>`；接主站后替换本函数即可。 */
function requireAccount(request: FastifyRequest): Account {
  const raw = String(request.headers.authorization ?? "");
  const token = raw.startsWith("Bearer ") ? raw.slice(7) : "";
  if (!token) throw err.needLogin();
  if (token === "demo") return store.account("demo-investor", "演示投资人");
  if (token.startsWith("dev:")) {
    const id = token.slice(4).trim();
    if (!id) throw err.needLogin();
    return store.account(id);
  }
  // TODO(接主站): 校验主站签发的 JWT / 短期 ticket，取 who.id 作为 accountId
  throw err.needLogin();
}

function requireAdmin(request: FastifyRequest): Account {
  const account = requireAccount(request);
  if (account.accountId !== "admin") throw err.forbidden("需要运营后台权限");
  return account;
}

function eventIdOf(request: FastifyRequest): string {
  const { eventId } = request.params as { eventId: string };
  if (eventId !== eventConfig.eventId) throw err.notFound("活动不存在");
  return eventId;
}

function idempotencyKey(request: FastifyRequest): string | null {
  const key = request.headers["idempotency-key"];
  return typeof key === "string" && key ? key : null;
}

export async function registerRoutes(app: FastifyInstance): Promise<void> {
  app.get("/health", async () => ({
    data: { ok: true, eventId: eventConfig.eventId, phase: phaseAt(now()) },
  }));

  // —— 会话（前端 client.ts 手写调用，不在 OpenAPI 里）——
  app.post(`${API}/auth/session`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    return {
      data: {
        token: `dev:${account.accountId}`,
        userId: account.accountId,
        nickname: account.nickname,
        balance: account.balance,
      },
    };
  });

  // —— 大盘 / 流水 / 榜单 ——
  app.get(`${API}/market`, async (request) => {
    eventIdOf(request);
    const listed = [...store.works.values()].filter((w) => w.status === "listed").length;
    return {
      data: {
        listed,
        headline: runtimeFlags.headline,
        asOf: now().toISOString(),
        categories,
        phase: phaseAt(now()),
      },
    };
  });

  app.get(`${API}/feed`, async (request) => {
    eventIdOf(request);
    return { data: { items: store.feedItems.slice(0, 50) } };
  });

  app.get(`${API}/rankings`, async (request) => {
    eventIdOf(request);
    const { board } = request.query as { board?: string };
    const current = now();
    const hidden = rankingsHiddenAt(current);
    const works = [...store.works.values()]
      .filter((w) => w.status === "listed")
      .map((w) => ({ workId: w.workId, votes: store.votesFor(w.workId) }));

    if (hidden) {
      // 12/28–12/30 隐藏排名：只回数量，不回顺序与票数
      return { data: { asOf: current.toISOString(), hidden, board: board ?? "main", items: [], investors: [], reviews: [] } };
    }

    const ranked = works
      .filter((w) => w.votes > 0)
      .sort((a, b) => b.votes - a.votes || a.workId.localeCompare(b.workId))
      .slice(0, 20)
      .map((row, index) => {
        const work = store.works.get(row.workId)!;
        return {
          rank: index + 1,
          workId: work.workId,
          number: work.number,
          title: work.title,
          category: work.category,
          author: work.author,
          // 公开页不显示票数与金额
          votes: null,
        };
      });

    const reviews = store.reviews
      .filter((r) => r.status === "published")
      .slice(0, 10)
      .map((r) => {
        const work = store.works.get(r.workId);
        const account = store.accounts.get(r.accountId);
        return {
          reviewId: r.reviewId,
          workId: r.workId,
          title: work?.title ?? "",
          number: work?.number ?? "",
          nickname: account?.nickname ?? "",
          avatarUrl: account?.avatarUrl ?? null,
          comment: r.comment,
          createdAt: r.createdAt,
        };
      });

    const investors = [...store.accounts.values()]
      .map((a) => ({ accountId: a.accountId, nickname: a.nickname, investedWorks: store.holdingsOf(a.accountId).length }))
      .filter((row) => row.investedWorks > 0)
      .sort((a, b) => b.investedWorks - a.investedWorks)
      .slice(0, 20)
      .map((row, index) => ({ rank: index + 1, ...row, balance: null }));

    return { data: { asOf: current.toISOString(), hidden, board: board ?? "main", items: ranked, investors, reviews } };
  });

  // —— 作品 ——
  app.get(`${API}/works`, async (request) => {
    eventIdOf(request);
    const { q, category, cursor, limit } = request.query as Record<string, string | undefined>;
    const normalize = (text: string) => text.toLowerCase().replace(/[\s-]/g, "");
    const needle = normalize(q ?? "");
    const matched = [...store.works.values()].filter(
      (w) =>
        w.status === "listed" &&
        (!category || w.category === category) &&
        (!needle || normalize(`${w.title}${w.number}`).includes(needle)),
    );
    const start = Number(cursor ?? 0) || 0;
    const size = Math.min(Number(limit ?? 12) || 12, 50);
    const items = matched.slice(start, start + size);
    const end = start + items.length;
    return { data: { items, total: matched.length, nextCursor: end < matched.length ? String(end) : null } };
  });

  app.post(`${API}/works`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const body = (request.body ?? {}) as Partial<Work> & { title?: string; description?: string };
    if (!body.title || String(body.title).trim().length < 2) throw err.invalid("作品名太短");
    if (!body.demoUrl) throw err.invalid("缺少演示链接");
    const mine = [...store.works.values()].filter((w) => w.authorId === account.accountId).length;
    if (mine >= eventConfig.maxWorksPerCreator) {
      throw err.conflict(`每位创作者最多挂牌 ${eventConfig.maxWorksPerCreator} 件`, "WORK_LIMIT");
    }
    const seq = String(store.works.size + 1).padStart(3, "0");
    const work: Work = {
      workId: crypto.randomUUID(),
      number: `VIBE-${seq}`,
      title: String(body.title).trim(),
      description: String(body.description ?? "").trim(),
      category: String(body.category ?? "其他"),
      coverUrl: body.coverUrl ?? null,
      demoUrl: String(body.demoUrl),
      videoUrl: body.videoUrl ?? null,
      tokenPay: Boolean(body.tokenPay),
      author: account.nickname,
      authorId: account.accountId,
      avatarUrl: account.avatarUrl,
      status: "pending",
      createdAt: now().toISOString(),
    };
    store.works.set(work.workId, work);
    return { data: { workId: work.workId, number: work.number, status: work.status } };
  });

  app.get(`${API}/works/random`, async (request) => {
    eventIdOf(request);
    const { category, q, exclude } = request.query as Record<string, string | undefined>;
    const pool = [...store.works.values()].filter(
      (w) => w.status === "listed" && w.workId !== exclude && (!category || w.category === category) && (!q || w.title.includes(q)),
    );
    if (!pool.length) throw err.notFound("没有找到符合条件的作品");
    return { data: pool[Math.floor(Math.random() * pool.length)] };
  });

  app.get(`${API}/works/:workId`, async (request) => {
    eventIdOf(request);
    const { workId } = request.params as { workId: string };
    const work = store.works.get(workId);
    if (!work) throw err.notFound("作品不存在");
    return { data: work };
  });

  app.put(`${API}/works/:workId`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const { workId } = request.params as { workId: string };
    const work = store.works.get(workId);
    if (!work) throw err.notFound("作品不存在");
    if (work.authorId !== account.accountId) throw err.forbidden("只能修改自己的作品");
    const body = (request.body ?? {}) as Partial<Work>;
    Object.assign(work, {
      title: body.title ?? work.title,
      description: body.description ?? work.description,
      category: body.category ?? work.category,
      demoUrl: body.demoUrl ?? work.demoUrl,
      videoUrl: body.videoUrl ?? work.videoUrl,
      tokenPay: body.tokenPay ?? work.tokenPay,
      status: "pending",
    });
    return { data: { workId: work.workId, status: work.status } };
  });

  // —— 投票（注资）——
  app.post(`${API}/works/:workId/investments`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const { workId } = request.params as { workId: string };
    const work = store.works.get(workId);
    if (!work) throw err.notFound("作品不存在");
    const body = (request.body ?? {}) as { amount?: number; comment?: string };
    const amount = Number(body.amount);
    const comment = String(body.comment ?? "");

    const alreadyInvested = store.holding(account.accountId, workId) > 0;
    assertInvest({
      account,
      work,
      amount,
      comment,
      distinctHoldings: store.holdingsOf(account.accountId).length,
      now: now(),
      oncePerWork: true, // 口径待确认：12.14 结论未限制同一作品多次投票
      alreadyInvested,
    });

    const key = idempotencyKey(request);
    if (key && store.idempotency.has(key)) return { data: store.idempotency.get(key) };

    account.balance -= amount;
    store.addInvestment({ accountId: account.accountId, workId, amount, comment, idempotencyKey: key });

    const result = {
      balance: account.balance,
      investedWorks: store.holdingsOf(account.accountId).length,
      diversified: store.holdingsOf(account.accountId).length >= 2,
      reallocationsUsed: account.reallocationsUsed,
      state: "accepted" as const,
    };
    if (key) store.idempotency.set(key, result);
    return { data: result };
  });

  app.get(`${API}/wallet`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    return {
      data: {
        balance: account.balance,
        investedWorks: store.holdingsOf(account.accountId).length,
        reallocationsUsed: account.reallocationsUsed,
        reallocationLimit: eventConfig.reallocationLimit,
        holdings: store.holdingsOf(account.accountId),
      },
    };
  });

  app.post(`${API}/portfolio/reallocate`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const body = (request.body ?? {}) as { fromWorkId?: string; toWorkId?: string | null; amount?: number };
    const fromWorkId = String(body.fromWorkId ?? "");
    const toWorkId = body.toWorkId ? String(body.toWorkId) : null;
    const amount = Number(body.amount);
    const fromAmount = store.holding(account.accountId, fromWorkId);
    const toWork = toWorkId ? store.works.get(toWorkId) ?? null : null;

    assertReallocate({ account, fromWorkId, toWorkId, amount, fromAmount, toWork, now: now() });
    assertRefundKeepsDiversification(store.holdingsOf(account.accountId).length);

    const key = store.holdingKey(account.accountId, fromWorkId);
    const rest = fromAmount - amount;
    if (rest > 0) store.holdings.set(key, rest);
    else store.holdings.delete(key);

    if (toWorkId) {
      const toKey = store.holdingKey(account.accountId, toWorkId);
      store.holdings.set(toKey, (store.holdings.get(toKey) ?? 0) + amount);
    } else {
      account.balance += amount;
    }
    account.reallocationsUsed += 1;

    return {
      data: {
        balance: account.balance,
        investedWorks: store.holdingsOf(account.accountId).length,
        reallocationsUsed: account.reallocationsUsed,
        reallocationLimit: eventConfig.reallocationLimit,
        state: "accepted" as const,
      },
    };
  });

  // —— 评语 ——
  app.post(`${API}/works/:workId/reviews`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const { workId } = request.params as { workId: string };
    if (!store.works.has(workId)) throw err.notFound("作品不存在");
    const body = (request.body ?? {}) as { comment?: string };
    const comment = String(body.comment ?? "");
    assertComment(comment);
    const review = {
      reviewId: crypto.randomUUID(),
      accountId: account.accountId,
      workId,
      comment,
      status: "published" as const,
      createdAt: now().toISOString(),
    };
    store.reviews.unshift(review);
    return { data: { reviewId: review.reviewId, status: review.status } };
  });

  // —— 分享发钞（本仓库新增：契约里缺这个接口，见 README）——
  app.post(`${API}/share/claims`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    const day = new Date(now().getTime() + 8 * 3600_000).toISOString().slice(0, 10);
    const used = store.shareClaims.filter((c) => c.accountId === account.accountId && c.day === day).length;
    if (used >= eventConfig.shareDailyBonusLimit) {
      throw err.conflict(`今天分享奖励已领满 ${eventConfig.shareDailyBonusLimit} 张`, "SHARE_LIMIT");
    }
    // TODO(接官网): 调官网 share_events 校验 friend 有效点击，并回写 status=paid
    store.shareClaims.push({ accountId: account.accountId, day, notes: 1, createdAt: now().toISOString() });
    account.balance += eventConfig.noteValue;
    return {
      data: {
        granted: 1,
        todayGranted: used + 1,
        dailyLimit: eventConfig.shareDailyBonusLimit,
        balance: account.balance,
      },
    };
  });

  // —— 收盘 ——
  app.get(`${API}/awards`, async (request) => {
    eventIdOf(request);
    if (!runtimeFlags.awardsPublished) return { data: { published: false, items: [] } };
    const settlement = computeSettlement({
      works: [...store.works.values()].map((w) => ({ workId: w.workId, votes: store.votesFor(w.workId) })),
      holdings: [...store.holdings].map(([key, amount]) => {
        const [accountId, workId] = key.split("|");
        return { accountId: accountId!, workId: workId!, amount };
      }),
    });
    return { data: { published: true, items: settlement.creators } };
  });

  app.get(`${API}/investor-report`, async (request) => {
    eventIdOf(request);
    const account = requireAccount(request);
    return {
      data: {
        investedWorks: store.holdingsOf(account.accountId).length,
        inviteCode: `LG-${account.accountId.slice(-6).toUpperCase()}`,
        link: `https://linkgen.cc/vibe/?ref=${account.accountId.slice(-6).toUpperCase()}&act=${eventConfig.eventId}`,
      },
    };
  });

  app.get(`${API}/works/:workId/report`, async (request) => {
    eventIdOf(request);
    const { workId } = request.params as { workId: string };
    const work = store.works.get(workId);
    if (!work) throw err.notFound("作品不存在");
    const rows = store.investments.filter((i) => i.workId === workId && i.status === "valid");
    return {
      data: {
        workId,
        number: work.number,
        title: work.title,
        investors: new Set(rows.map((r) => r.accountId)).size,
        mine: rows.filter((r) => r.accountId === requireAccount(request).accountId).length,
        // 票数不公开，仅后台结算可见
      },
    };
  });

  // —— 运营后台 ——
  app.get(`${API}/admin/reviews`, async (request) => {
    eventIdOf(request);
    requireAdmin(request);
    const pendingWorks = [...store.works.values()].filter((w) => w.status === "pending");
    return { data: { works: pendingWorks, reviews: store.reviews.slice(0, 50) } };
  });

  app.post(`${API}/admin/works/:workId/review`, async (request) => {
    eventIdOf(request);
    requireAdmin(request);
    const { workId } = request.params as { workId: string };
    const work = store.works.get(workId);
    if (!work) throw err.notFound("作品不存在");
    const body = (request.body ?? {}) as { approve?: boolean; reason?: string };
    work.status = body.approve ? "listed" : "rejected";
    work.rejectReason = body.approve ? null : String(body.reason ?? "内容不合规");
    return { data: { workId, status: work.status } };
  });

  app.post(`${API}/admin/reviews/:reviewId`, async (request) => {
    eventIdOf(request);
    requireAdmin(request);
    const { reviewId } = request.params as { reviewId: string };
    const review = store.reviews.find((r) => r.reviewId === reviewId);
    if (!review) throw err.notFound("评语不存在");
    const body = (request.body ?? {}) as { action?: "hide" | "restore" };
    review.status = body.action === "restore" ? "published" : "hidden";
    return { data: { reviewId, status: review.status } };
  });

  app.patch(`${API}/admin/event`, async (request) => {
    eventIdOf(request);
    requireAdmin(request);
    const body = (request.body ?? {}) as Partial<typeof runtimeFlags>;
    if (typeof body.tradingEnabled === "boolean") runtimeFlags.tradingEnabled = body.tradingEnabled;
    if (typeof body.awardsPublished === "boolean") runtimeFlags.awardsPublished = body.awardsPublished;
    if (typeof body.headline === "string") runtimeFlags.headline = body.headline;
    if (typeof body.pickOfTheDay === "string") runtimeFlags.pickOfTheDay = body.pickOfTheDay;
    return { data: { ...runtimeFlags, phase: phaseAt(now()) } };
  });

  app.get(`${API}/admin/settlement`, async (request) => {
    eventIdOf(request);
    requireAdmin(request);
    const settlement = computeSettlement({
      works: [...store.works.values()].map((w) => ({ workId: w.workId, votes: store.votesFor(w.workId) })),
      holdings: [...store.holdings].map(([key, amount]) => {
        const [accountId, workId] = key.split("|");
        return { accountId: accountId!, workId: workId!, amount };
      }),
    });
    return { data: settlement };
  });
}
