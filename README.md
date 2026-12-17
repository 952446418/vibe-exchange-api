# 2026 Vibe 年度小赏 · 活动后端

LinkGen 主站负责账号与会话，**本服务只做活动能力**：挂牌、百元大钞投票、改投、评语、分享发钞、榜单、结算。
百元大钞只计票，TokenPay 算力另算，两条链路不混账。

- 技术栈：Python 3.11+ / FastAPI / Pydantic v2 / uvicorn
- 契约：FastAPI 生成的 `/openapi.json` 是唯一来源，前端据此生成类型
- 响应包：成功 `{ "data": ... }`，失败 `{ "error": { "code", "message" } }`
- 当前状态：24 个操作全跑通、37 个测试绿；**内存存储**，未接库、未接主站身份

## 本地跑

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

.venv/bin/python -m uvicorn app.main:app --port 4317 --reload
# 文档：http://127.0.0.1:4317/docs
# 契约：http://127.0.0.1:4317/openapi.json
```

端口固定 **4317**：前端 `vibe/vite.config.ts` 的 dev 代理默认指向 `http://127.0.0.1:4317`，改端口要同步改前端。

冒烟（把时间拨到投票期，不用等 12/21）：

```bash
VIBE_CLOCK=2026-12-22T10:00:00+08:00 .venv/bin/python -m uvicorn app.main:app --port 4317
curl -s http://127.0.0.1:4317/health
curl -s -X POST "http://127.0.0.1:4317/api/v1/events/vibe-2026/works/w-001/investments" \
  -H "Authorization: Bearer dev:me" -H "Content-Type: application/json" \
  -d '{"amount":100,"comment":"这个作品真的很有意思"}'
```

测试：

```bash
.venv/bin/python -m pytest -q
```

## 前端怎么接（四件事）

1. **eventId 是 `vibe-2026`**。他们 `client.ts` 里写死的是带横线的那版；本服务两个写法都收，规范值取 `vibe-2026`。
2. **关掉内存假数据**：`VITE_BROWSER_DEMO=false`（或删掉这个环境变量），dev 环境由 vite 代理转到 4317。
3. **契约同步脚本要改**。他们的 `vibe/scripts/sync-contract.mjs` 现在是「读同级仓库的 `src/contract.ts` 再跑 Node」，后端换语言后要变成拉 URL：

   ```js
   const url = process.env.VIBE_OPENAPI_URL ?? "http://127.0.0.1:4317/openapi.json";
   const spec = await (await fetch(url)).json();
   ```

   这处改动在他们仓库里，需要 samlaying 点头。改完 `npm run contract` 产出的 `schema.d.ts` 与现在结构一致（路径、参数名都没变）。
4. **生产要走同域反代**。活动页挂在 `linkgen.cc/vibe/`，接口同源调用 `/api/v1/events/...`，nginx 需要把 `/api/v1/events/` 和 `/media/` 反代到本服务，否则跨域。

## 目录

| 路径 | 作用 |
| --- | --- |
| `app/main.py` | 应用装配：错误包、访问日志、CORS、健康检查、静态目录 |
| `app/config.py` | 活动规则常量、时间阶段、运行期开关 |
| `app/schemas.py` | 所有出入参模型（前端类型来源） |
| `app/domain/rules.py` | 纯规则校验，一条规则一个函数 |
| `app/domain/settlement.py` | 收盘结算，只出比例不出金额 |
| `app/domain/clock.py` | 可拨动时钟（`VIBE_CLOCK`） |
| `app/store/memory.py` | 内存存储 + 12 件种子作品，接库时只换这层 |
| `app/routers/` | 按业务分文件：会话 / 行情 / 作品 / 投票 / 评语 / 发钞 / 后台 / 上传 |
| `db/schema.sql` | MySQL 8 建表，字段与存储记录一一对应 |
| `tests/` | 规则、结算、接口三层，37 个用例 |
| `reference/fastify-spec/` | 上一版 TS/Fastify 骨架，归档为「可执行规格」，不要在这里改代码 |

## 规则口径（12.14 会议锁定）

| 规则 | 值 | 落点 |
| --- | --- | --- |
| 初始发钞 | 登录即领 3 张，每张 100 票（100 元） | `config.initial_notes` |
| 分享发钞 | 每自然日最多再 +3 张，不做签到 | `POST /share/claims` |
| 评语 | 投票/改投/只评都要 ≥8 字（去空白计） | `rules.assert_comment` |
| 改投 | 每人最多 3 次 | `rules.assert_reallocate` |
| 锁仓 | 12/28 00:00 起禁改投，仍可投新票 | `config.reallocate_until` |
| 截止 | 12/30 24:00 未投作废 | `config.close_at` |
| 放榜 | 12/31 20:00 | `config.awards_at` |
| 排名隐藏 | 12/28–12/30 只回数量 | `rankings_hidden_at` |
| 挂牌上限 | 每人最多 3 件 | `config.max_works_per_creator` |
| 公开页 | 不显示票数与金额 | `RankedRow.votes` 恒 null |

结算（只出比例，金额等合作方定）：

```
创作者池 = 总池 70%，Top1–5 权重 25 / 15 / 12 / 10 / 8 (%)
投资人池 = 总池 30%，Top1–5 名次子池 40 / 30 / 15 / 10 / 5 (%)
子池内按「个人对该作品的有效票数」占比分配
```

注意 25+15+12+10+8 本身就等于 70，**不要再乘 0.7**。

## 接口一览

22 个业务操作 + `/health` + `POST /uploads`（新增），共 24 个。分组：

| 分组 | 接口 |
| --- | --- |
| 会话 | `POST /auth/session` |
| 行情 | `GET /market`、`GET /feed`、`GET /rankings` |
| 作品 | `GET/POST /works`、`GET /works/random`、`GET|PUT /works/{workId}`、`GET /works/{workId}/report` |
| 投票 | `POST /works/{workId}/investments`、`GET /wallet`、`POST /portfolio/reallocate` |
| 评语 | `POST /works/{workId}/reviews` |
| 发钞 | `POST /share/claims` |
| 收盘 | `GET /awards`、`GET /investor-report` |
| 后台 | `GET /admin/reviews`、`POST /admin/works/{workId}/review`、`POST /admin/reviews/{reviewId}`、`PATCH /admin/event`、`GET /admin/settlement` |
| 上传 | `POST /uploads` |

前端已发出 `Idempotency-Key` 的写接口（投票、改投、投稿、评语）都会按 key 去重；重放直接返回首次结果。

## 和上一版 TS 骨架的差异（都是真问题）

| # | 问题 | 现在 |
| --- | --- | --- |
| 1 | eventId 写成 `vibe2026`，前端用的是 `vibe-2026`，联调必然 404 | 两个都收，规范值 `vibe-2026` |
| 2 | 前端在调 `POST /uploads` 传封面，后端没有这个接口，挂牌走不下去 | 已实现，落 `var/media` 并挂 `/media`，接 COS 只换一个函数 |
| 3 | `tradingEnabled` 开关存了但没人读，关了照样能投票 | 写操作统一 `ensure_trading()` |
| 4 | 幂等重放在校验之后判断，网络重试会被「已投过」挡回 409 | 先查幂等，再校验 |
| 5 | 改投把「分批原则」套在所有改投上，持 1 件时连换仓都不给 | 只在「退回余额」时校验 |
| 6 | 公开接口把 `rejectReason` / `haltedReason` 一起吐出去 | 拆成 `Work`（公开）与 `WorkAdmin`（后台） |
| 7 | 改投返回体缺 `holdings`，与契约的 Wallet 不一致 | 统一返回 Wallet |
| 8 | 演示地址没校验，`javascript:` 也能存进去 | 只收 http/https |

## 部署要注意的坑

- **只能单进程跑**：内存存储，`--workers 2` 会让两个进程各记一份账。接上数据库之前 `--workers 1`。
- **重启即清零**：没有持久化，重启发钞、投票、作品全没。生产前必须先落 `db/schema.sql`。
- **`/media` 是本地盘**：容器重建或多机部署会丢图，上线换 COS/OSS 并设 `MEDIA_BASE_URL`。
- 时间口径全部按北京时间，服务器时区无所谓；但**系统时间要准**，锁仓和截止全靠它。

## 还没做

每日 12:00 榜单快照、大厅 60s 缓存、写入限流、异常票剔除（`event_investments.status` 已留位）、后台操作审计（`event_admin_audit` 已建表未写）、结算导出与发放、TokenPay 调用记录对账。

## 待确认（外部拍板，不阻塞主流程）

1. 主站身份校验方式（CloudBase JWT 验签 vs 校验接口；取 `web_accounts.id` 还是 `users.openid`）
2. 同一作品能否重复投票（当前 `VIBE_ONCE_PER_WORK=true`，一行可关）
3. 奖金总额、发放方式（直充/兑换码）、开票口径
4. 数据库选型与部署地（国内备案 vs 香港/海外兜底）
5. 是否允许 HTML/ZIP 形态投稿（涉及活动站 iframe 容器与内容安全策略）
6. 体验金 ¥128 还是 ¥58（文档里两个数字打架）
7. 同分排序与并列名次处理
