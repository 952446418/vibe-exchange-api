# vibe-exchange-api

2026 Vibe 年度小赏（LinkGen × 观猹 TokenPay）活动后端。LinkGen 主站负责注册登录、会话和个人中心，**本服务只做活动能力**：挂牌、百元大钞投票、改投、评语、分享发钞、榜单与收盘结算。

## 边界（来自 12.14 会议结论）

- 百元大钞只计票、只参与奖金分配比例，不可提现；TokenPay 算力用于真实调用与作者分润，**两套账不合并**。
- 活动侧不建账号表、不建会话表，只存主站账号 id（`web_accounts.id` 或 `users.openid`）。
- 公开页面不显示票数与金额；12/28–12/30 隐藏排名；12/31 收盘放榜。

## 快速开始

需要 Node ≥ 22.6（使用 `--experimental-strip-types` 直接跑 TS，无需构建）。

```bash
npm install
npm run dev            # http://127.0.0.1:4317
npm test               # 规则 / 结算 / 接口共 20 个用例
npm run check          # tsc --noEmit
npm run --silent contract > openapi.json   # 给前端 openapi-typescript 用
```

身份是 Day 0 的 mock：`Authorization: Bearer dev:<accountId>`（`Bearer demo` 用固定演示账号，`dev:admin` 是后台）。接主站时只替换 `src/routes/index.ts` 里的 `requireAccount`。

演练时可用 `VIBE_CLOCK=2026-12-29T10:00:00+08:00 npm run dev` 把时钟拨到锁仓期。

## 接口清单（22 个操作）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/events/{eventId}/auth/session` | 主站登录态换活动 token |
| GET | `.../market` | 大盘：挂牌数、快讯、分类、阶段 |
| GET | `.../feed` | 最近 50 条投票流水 |
| GET | `.../rankings?board=` | 榜单；锁仓期 `hidden=true` 且不返回顺序 |
| GET | `.../works` | 挂牌大厅（q / category / cursor / limit） |
| POST | `.../works` | 提交作品，每人上限 3 件 |
| GET | `.../works/random` | 盲盒打新 |
| GET | `.../works/{workId}` | 作品详情 |
| PUT | `.../works/{workId}` | 编辑作品（改后重新进审核） |
| POST | `.../works/{workId}/investments` | 投票，1 张 = 100 票 + ≥8 字评语 |
| GET | `.../wallet` | 余额、已投件数、改投次数 |
| POST | `.../portfolio/reallocate` | 改投（≤3 次，12/28 锁仓） |
| POST | `.../works/{workId}/reviews` | 只评不投 |
| POST | `.../share/claims` | **新增**：领当日分享奖励，每天最多 +3 张 |
| GET | `.../awards` | 收盘公示，`published` 才返回名单 |
| GET | `.../investor-report` | 投资人的邀请码与战绩 |
| GET | `.../works/{workId}/report` | 单件作品的持仓视角（不含票数） |
| GET | `.../admin/reviews` | 审核队列：挂牌 + 评语 + 熔断复核 |
| POST | `.../admin/works/{workId}/review` | 作品过审 / 驳回 |
| POST | `.../admin/reviews/{reviewId}` | 评语隐藏 / 恢复 |
| PATCH | `.../admin/event` | 开关盘、放榜、改播报文案 |
| GET | `.../admin/settlement` | 结算预览（只出比例） |

响应统一 `{ data }`，错误统一 `{ error: { code, message } }`。

## 规则矩阵

| 规则 | 实现位置 | 当前口径 |
| --- | --- | --- |
| 初始 3 张 × 100 票 | `store.account()` | 主站账号首次进活动即发放 |
| 投票金额 | `assertNoteAmount` | 100 的整数倍、不超余额 |
| 评语 ≥8 字 | `assertComment` | 去空白字符后计数 |
| 不能投自己 | `assertInvest` | `authorId === accountId` |
| 余额花到 0 前 ≥2 件 | `assertInvest` | 按「本次计入后」的不同作品数判断 |
| 每件只能投一次 | `assertInvest` | **待产品确认**，当前 `oncePerWork = true` |
| 改投 ≤3 次、12/28 锁仓 | `assertReallocate` | 锁仓期仍可投新票 |
| 分享 +3 张/天 | `POST /share/claims` | 自然日按北京时间切分 |
| 12/30 24:00 截止 | `phaseAt` | 之后 `EVENT_CLOSED` |

## 结算（`src/lib/settlement.ts`）

- 创作者：Top1–5 权重 **25/15/12/10/8 %**（合计 70%），直接是占总奖金池比例。
- 投资人：名次子池 **40/30/15/10/5 %** × 30%，子池内按个人对该作品的有效票数占比分配。
- 只输出「占总池比例」，奖金总额确定后用 `splitAmount(share, totalPool)` 换金额。
- 同分暂按「票数降序、workId 升序」，**待产品确认**。

## 目录

```
src/
  contract.ts        唯一契约源（OpenAPI 3.1）
  server.ts          Fastify 入口：错误包、请求日志、健康检查
  config.ts          时间口径与运行期开关
  errors.ts          统一错误码
  lib/rules.ts       纯规则校验（可单测）
  lib/settlement.ts  收盘结算算法
  lib/clock.ts       统一时钟（VIBE_CLOCK 可拨表）
  routes/index.ts    全部路由
  store/index.ts     Day 0 内存存储 + 12 件种子作品
db/schema.sql        MySQL 8 建表（选型待确认）
tests/               规则、结算、接口
```

## 尚未接入（都是显式 TODO）

1. **主站身份校验**：现在只认 mock token；主站是 CloudBase，需要拿到 JWT 或校验接口，并确定取哪个 id。
2. **分享发钞**：要读官网 `share_events` 里 `type=invite_signup`、`status=pending` 的记录校验有效点击，发完回写 `paid`。
3. **真实数据库**：`store/` 是内存实现，接库只换这一层，路由与规则不动。
4. **定时任务**：每日 12:00 榜单快照（落 `event_rankings`）、12/31 结算全量快照。
5. **风控**：同 IP 段异动熔断、评语去重降权、后台复核返还本金，目前只有 `status` 字段与接口位。
6. **TokenPay**：调用记录与分润未接，`event_token_calls` 已留表。

## 待确认（阻塞开发的程度从高到低）

1. 投票粒度：一次能否投多张？同一作品是否只能投一次？（前端 demo 与 12.14 结论不一致）
2. 「最佳投资人」按什么算回报：钞票不可提现，回报只能等于结算分到的奖金，公式需确认。
3. 同分排序与并列名次的奖金处理。
4. 奖金总额与发放方式（直充 / 兑换码），影响结算导出格式。
5. 数据库与部署地：国内备案 or 12/18 前切香港兜底。
