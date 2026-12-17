// 唯一契约源。前端 `npm run contract` 从这里导出 OpenAPI 并生成 TypeScript 类型。
// 约定：所有业务响应包一层 { data }，错误统一 { error: { code, message } }。
// 运行 `npm run contract` 可打印 JSON。

const envelope = (schema: unknown) => ({
  type: "object",
  required: ["data"],
  properties: { data: schema },
});

const ok = (schema: unknown, description = "成功") => ({
  description,
  content: { "application/json": { schema: envelope(schema) } },
});

const failure = {
  description: "失败",
  content: { "application/json": { schema: { $ref: "#/components/schemas/Error" } } },
};

const ref = (name: string) => ({ $ref: `#/components/schemas/${name}` });

const pathParam = (name: string) => ({
  name,
  in: "path",
  required: true,
  schema: { type: "string" },
});

const eventParams = [pathParam("eventId")];

const workRefParam = [pathParam("eventId"), pathParam("workId")];

export const contract = {
  openapi: "3.1.0",
  info: {
    title: "2026 Vibe 年度小赏 · 活动后端",
    version: "0.1.0",
    description:
      "LinkGen 主站负责账号与会话，本服务只做活动能力：挂牌、百元大钞投票、改投、评语、分享发钞、榜单与结算。百元大钞只计票，TokenPay 算力另算，两者不混账。",
  },
  servers: [{ url: "http://127.0.0.1:4317" }],
  components: {
    securitySchemes: {
      bearer: { type: "http", scheme: "bearer", description: "主站登录态换来的活动 token" },
    },
    schemas: {
      Error: {
        type: "object",
        required: ["error"],
        properties: {
          error: {
            type: "object",
            required: ["code", "message"],
            properties: {
              code: { type: "string", examples: ["NEED_LOGIN", "ALREADY_INVESTED"] },
              message: { type: "string" },
            },
          },
        },
      },
      Work: {
        type: "object",
        required: ["workId", "number", "title", "category", "author", "authorId", "status"],
        properties: {
          workId: { type: "string" },
          number: { type: "string", examples: ["VIBE-001"] },
          title: { type: "string" },
          description: { type: "string" },
          category: { type: "string" },
          coverUrl: { type: ["string", "null"] },
          demoUrl: { type: "string" },
          videoUrl: { type: ["string", "null"] },
          tokenPay: { type: "boolean" },
          author: { type: "string" },
          authorId: { type: "string" },
          avatarUrl: { type: ["string", "null"] },
          status: { type: "string", enum: ["pending", "listed", "rejected", "halted"] },
          createdAt: { type: "string" },
        },
      },
      WorkPage: {
        type: "object",
        required: ["items", "total", "nextCursor"],
        properties: {
          items: { type: "array", items: ref("Work") },
          total: { type: "integer" },
          nextCursor: { type: ["string", "null"] },
        },
      },
      Market: {
        type: "object",
        required: ["listed", "headline", "asOf", "categories"],
        properties: {
          listed: { type: "integer" },
          headline: { type: "string" },
          asOf: { type: "string" },
          categories: { type: "array", items: { type: "string" } },
          phase: { type: "string", enum: ["before_open", "voting", "locked", "closed"] },
        },
      },
      FeedItem: {
        type: "object",
        properties: {
          workId: { type: "string" },
          title: { type: "string" },
          number: { type: "string" },
          nickname: { type: "string" },
          avatarUrl: { type: ["string", "null"] },
          createdAt: { type: "string" },
        },
      },
      Rankings: {
        type: "object",
        required: ["asOf", "items"],
        properties: {
          asOf: { type: "string" },
          hidden: { type: "boolean" },
          board: { type: "string" },
          items: { type: "array", items: { type: "object", additionalProperties: true } },
          investors: { type: "array", items: { type: "object", additionalProperties: true } },
          reviews: { type: "array", items: { type: "object", additionalProperties: true } },
        },
      },
      Wallet: {
        type: "object",
        required: ["balance", "investedWorks", "reallocationsUsed", "reallocationLimit"],
        properties: {
          balance: { type: "integer" },
          investedWorks: { type: "integer" },
          reallocationsUsed: { type: "integer" },
          reallocationLimit: { type: "integer" },
          holdings: {
            type: "array",
            items: {
              type: "object",
              properties: { workId: { type: "string" }, amount: { type: "integer" } },
            },
          },
        },
      },
      InvestResult: {
        type: "object",
        required: ["balance", "investedWorks", "diversified", "reallocationsUsed", "state"],
        properties: {
          balance: { type: "integer" },
          investedWorks: { type: "integer" },
          diversified: { type: "boolean" },
          reallocationsUsed: { type: "integer" },
          state: { type: "string", enum: ["accepted"] },
        },
      },
      Awards: {
        type: "object",
        required: ["published", "items"],
        properties: {
          published: { type: "boolean" },
          items: { type: "array", items: { type: "object", additionalProperties: true } },
        },
      },
      Session: {
        type: "object",
        required: ["token", "userId", "nickname", "balance"],
        properties: {
          token: { type: "string" },
          userId: { type: "string" },
          nickname: { type: "string" },
          balance: { type: "integer" },
        },
      },
      Settlement: {
        type: "object",
        properties: {
          ranked: { type: "array", items: { type: "object", additionalProperties: true } },
          creators: { type: "array", items: { type: "object", additionalProperties: true } },
          investors: { type: "array", items: { type: "object", additionalProperties: true } },
          creatorTotal: { type: "number" },
          investorTotal: { type: "number" },
        },
      },
    },
  },
  paths: {
    "/api/v1/events/{eventId}/auth/session": {
      post: {
        tags: ["会话"],
        summary: "用主站登录态换活动会话",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: { 200: ok(ref("Session")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/market": {
      get: {
        tags: ["行情"],
        summary: "大盘",
        parameters: eventParams,
        responses: { 200: ok(ref("Market")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/feed": {
      get: {
        tags: ["行情"],
        summary: "近期注资 · 最新 50 条",
        parameters: eventParams,
        responses: {
          200: ok({ type: "object", properties: { items: { type: "array", items: ref("FeedItem") } } }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/rankings": {
      get: {
        tags: ["行情"],
        summary: "榜单（12/28–12/30 隐藏排名）",
        parameters: [
          ...eventParams,
          { name: "board", in: "query", schema: { type: "string", enum: ["main", "investors", "reviews", "fun"] } },
        ],
        responses: { 200: ok(ref("Rankings")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/works": {
      get: {
        tags: ["作品"],
        summary: "挂牌大厅",
        parameters: [
          ...eventParams,
          { name: "q", in: "query", schema: { type: "string" } },
          { name: "category", in: "query", schema: { type: "string" } },
          { name: "cursor", in: "query", schema: { type: "string" } },
          { name: "limit", in: "query", schema: { type: "integer", maximum: 50 } },
        ],
        responses: { 200: ok(ref("WorkPage")), default: failure },
      },
      post: {
        tags: ["作品"],
        summary: "提交作品（每位创作者最多 3 件）",
        parameters: eventParams,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                required: ["title", "demoUrl"],
                properties: {
                  title: { type: "string" },
                  description: { type: "string" },
                  category: { type: "string" },
                  coverUrl: { type: "string" },
                  demoUrl: { type: "string" },
                  videoUrl: { type: ["string", "null"] },
                  tokenPay: { type: "boolean" },
                },
              },
            },
          },
        },
        responses: {
          200: ok({
            type: "object",
            properties: {
              workId: { type: "string" },
              number: { type: "string" },
              status: { type: "string" },
            },
          }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/works/random": {
      get: {
        tags: ["作品"],
        summary: "盲盒打新",
        parameters: [
          ...eventParams,
          { name: "q", in: "query", schema: { type: "string" } },
          { name: "category", in: "query", schema: { type: "string" } },
          { name: "exclude", in: "query", schema: { type: "string" } },
        ],
        responses: { 200: ok(ref("Work")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/works/{workId}": {
      get: {
        tags: ["作品"],
        summary: "作品详情",
        parameters: workRefParam,
        responses: { 200: ok(ref("Work")), default: failure },
      },
      put: {
        tags: ["作品"],
        summary: "编辑作品（改后重新进审核）",
        parameters: workRefParam,
        security: [{ bearer: [] }],
        requestBody: { required: false, content: { "application/json": { schema: ref("Work") } } },
        responses: {
          200: ok({ type: "object", properties: { workId: { type: "string" }, status: { type: "string" } } }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/works/{workId}/investments": {
      post: {
        tags: ["投票"],
        summary: "注资（1 张 = 100 票，须 ≥8 字评语）",
        parameters: workRefParam,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                required: ["amount", "comment"],
                properties: {
                  amount: { type: "integer", multipleOf: 100, minimum: 100 },
                  comment: { type: "string", minLength: 8 },
                },
              },
            },
          },
        },
        responses: { 200: ok(ref("InvestResult")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/wallet": {
      get: {
        tags: ["投票"],
        summary: "活动钱包",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: { 200: ok(ref("Wallet")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/portfolio/reallocate": {
      post: {
        tags: ["投票"],
        summary: "改投（上限 3 次，12/28 锁仓）",
        parameters: eventParams,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                required: ["fromWorkId", "amount"],
                properties: {
                  fromWorkId: { type: "string" },
                  toWorkId: { type: ["string", "null"], description: "传 null 表示退回余额" },
                  amount: { type: "integer", multipleOf: 100, minimum: 100 },
                },
              },
            },
          },
        },
        responses: { 200: ok(ref("Wallet")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/works/{workId}/reviews": {
      post: {
        tags: ["评语"],
        summary: "只评不投",
        parameters: workRefParam,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                required: ["comment"],
                properties: { comment: { type: "string", minLength: 8 } },
              },
            },
          },
        },
        responses: {
          200: ok({ type: "object", properties: { reviewId: { type: "string" }, status: { type: "string" } } }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/share/claims": {
      post: {
        tags: ["发钞"],
        summary: "领取今日分享奖励（每日最多 +3 张）",
        description: "新增接口：前端契约原先缺少发钞入口。需校验官网 share_events 里的有效点击后发放。",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: {
          200: ok({
            type: "object",
            properties: {
              granted: { type: "integer" },
              todayGranted: { type: "integer" },
              dailyLimit: { type: "integer" },
              balance: { type: "integer" },
            },
          }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/awards": {
      get: {
        tags: ["收盘"],
        summary: "收盘公示（published 才展示）",
        parameters: eventParams,
        responses: { 200: ok(ref("Awards")), default: failure },
      },
    },
    "/api/v1/events/{eventId}/investor-report": {
      get: {
        tags: ["收盘"],
        summary: "投资人的邀请码与战绩",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: {
          200: ok({
            type: "object",
            properties: {
              investedWorks: { type: "integer" },
              inviteCode: { type: "string" },
              link: { type: "string" },
            },
          }),
          default: failure,
        },
      },
    },
    "/api/v1/events/{eventId}/works/{workId}/report": {
      get: {
        tags: ["收盘"],
        summary: "单件作品的持仓视角（不含票数）",
        parameters: workRefParam,
        security: [{ bearer: [] }],
        responses: { 200: ok({ type: "object", additionalProperties: true }), default: failure },
      },
    },
    "/api/v1/events/{eventId}/admin/reviews": {
      get: {
        tags: ["后台"],
        summary: "审核队列：挂牌 + 评语 + 熔断复核",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: { 200: ok({ type: "object", additionalProperties: true }), default: failure },
      },
    },
    "/api/v1/events/{eventId}/admin/works/{workId}/review": {
      post: {
        tags: ["后台"],
        summary: "作品过审 / 驳回",
        parameters: workRefParam,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                required: ["approve"],
                properties: { approve: { type: "boolean" }, reason: { type: "string" } },
              },
            },
          },
        },
        responses: { 200: ok({ type: "object", additionalProperties: true }), default: failure },
      },
    },
    "/api/v1/events/{eventId}/admin/reviews/{reviewId}": {
      post: {
        tags: ["后台"],
        summary: "评语隐藏 / 恢复",
        parameters: [...eventParams, pathParam("reviewId")],
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: { type: "object", properties: { action: { type: "string", enum: ["hide", "restore"] } } },
            },
          },
        },
        responses: { 200: ok({ type: "object", additionalProperties: true }), default: failure },
      },
    },
    "/api/v1/events/{eventId}/admin/event": {
      patch: {
        tags: ["后台"],
        summary: "活动配置（开关盘 / 榜单 / 播报文案）",
        parameters: eventParams,
        security: [{ bearer: [] }],
        requestBody: {
          required: true,
          content: {
            "application/json": {
              schema: {
                type: "object",
                properties: {
                  tradingEnabled: { type: "boolean" },
                  awardsPublished: { type: "boolean" },
                  headline: { type: "string" },
                  pickOfTheDay: { type: "string" },
                },
              },
            },
          },
        },
        responses: { 200: ok({ type: "object", additionalProperties: true }), default: failure },
      },
    },
    "/api/v1/events/{eventId}/admin/settlement": {
      get: {
        tags: ["后台"],
        summary: "结算预览（只出比例，不出金额）",
        parameters: eventParams,
        security: [{ bearer: [] }],
        responses: { 200: ok(ref("Settlement")), default: failure },
      },
    },
  },
} as const;
