# LinkGen · 2026 Vibe 年度小赏（活动工程）

官网 `linkgen.cc` 负责账号与社区，**本仓库是活动站的前后端工程**：投票大厅、百元大钞、榜单与结算，前后端同仓维护。

原型仓库 `samlaying/linkgen-vibe-demo` 的前端已一次性导入 `web/`，之后归本仓维护，不再自动跟随上游（见 `web/PROVENANCE.md`）。

## 目录

| 路径 | 说明 |
| --- | --- |
| `web/` | 前端：React 19 + Vite 8 + TS，HashRouter，页面在 `/vibe/` |
| `api/` | 后端：Python 3.11+ / FastAPI / Pydantic v2 |
| `contracts/openapi.json` | **契约唯一生成物**：api 产出、web 消费，不要手改 |
| `reference/fastify-spec/` | 早期 TS/Fastify 骨架，只读归档，不参与运行 |
| `scripts/dev.sh` | 一条命令同时起前后端 |

## 跑起来

```bash
# 后端（首次）
cd api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --port 4317 --reload

# 前端（另一终端，首次）
cd web && npm ci && npm run dev      # http://127.0.0.1:4318
```

或者：

```bash
bash scripts/dev.sh
```

前端默认走真实后端（`VITE_BROWSER_DEMO` 不设即为 false），vite 把 `/api/v1/events/` 代理到 `127.0.0.1:4317`。

## 改接口的固定流程

```bash
# 1. 改后端模型 / 路由
vim api/app/schemas.py
# 2. 重新生成契约
cd api && python scripts/export_openapi.py
# 3. 前端重新生成类型
cd ../web && npm run contract
# 4. 前端编译，报错的地方就是契约变更点
npm run check
```

契约只有一个来源。任何一步跳过，前端类型就会和实现漂移。

## 契约兼容的四条硬约束

前后端同仓后最容易踩的坑，都写在这里，改接口前先看一遍：

1. **operationId 必须锁死**。前端代码里写的是 `operations["getWork"]`、`Data<"getMarket">`，FastAPI 默认会生成 `get_work_api_v1_events__eventId__works__workId__get`，对不上就整片类型退化成 `{}`/`unknown`。映射表在 `api/app/main.py` 的 `OPERATION_IDS`，新增路由必须登记，否则 `npm run check` 会炸。
2. **每条成功响应都带 `requestId`**（`Envelope` 自动填，响应头同时回 `X-Request-Id`），日志里同一个 id 可直接搜。
3. **作品状态对内四态、对外三态**：内部 `pending/listed/rejected/halted`，公开视图统一映射成 `pending/listed/paused`（`rejected`、`halted` 都说成 `paused`＝停牌复核中），前端 `Work.tsx` 就是按 `paused` 写的。
4. **前端那份 `schema.d.ts` 才是真实契约**：原型仓库里的 `contract.ts` 与它已经不一致（榜单、奖项结构差得较多），以 `schema.d.ts` 和页面实际取用的字段为准。榜单 `items` 只要 `rank/workId/number/title`，奖项是 `{prize, nickname, work?, detail?}` 的展示行，不是结算内部结构。


## 用户体系：用户是我们的，登录可以是别人的

`event_users.uid` 由我们自己生成，是余额、持仓、投票、评语的唯一主键；主站统一登录只在
`event_user_identities` 里留一条 `linkgen:<主站id> → 我们的 uid` 的绑定。这样做的好处：

- 每次请求认自己的 uid，不必回调主站，主站抖动/换域名不影响活动
- 以后接第二个来源（微信、手机号）只是多一条 identity，不用改业务表
- 用户行为（`event_user_events`）沉淀在我们库里，漏斗/留存/归因自己做

| 接口 | 用途 |
| --- | --- |
| `POST /auth/sso` | 主站票据换活动 token；首次自动开号，复访自动认人 |
| `POST /auth/bind` | 已登录用户绑定主站身份；若该身份已有旧号，自动合并（保留当前 uid、余额去重） |
| `POST /auth/register` | 活动内注册（私有化/联调），受 `VIBE_IDENTITY_MODE` 控制 |
| `GET /me` | 资料 + 行为统计，前端「我的」直接用 |
| `GET /admin/users`、`GET /admin/events` | 后台用户列表与行为事件流（做分析用） |

合并规则：持仓/投票/评语/发钞记录全部迁移，`reallocationsUsed` 取较大值，`riskFlags` 取并集，
余额按「两份相加再减一份初始 3 张」——否则「先本地注册、再绑主站」就能白拿两份额度。

## 安全与风控

身份、限流、防小号、审计都已落在仓库里，设计说明见 `../安全与防作弊.md`（同目录资料夹）。

| 环境变量 | 默认 | 作用 |
| --- | --- | --- |
| `VIBE_ENV` | `dev` | 置 `prod` 后强制要求密钥、关闭 dev token |
| `VIBE_SESSION_SECRET` | 无 | token 签名密钥；`prod` 不配直接启动失败 |
| `VIBE_ALLOW_DEV_TOKENS` | 非 prod 为 true | `Bearer dev:<id>` 是否可用；上线必须关 |
| `VIBE_TRUST_PROXY` | `1` | 是否信 `X-Forwarded-For`（nginx 反代时开） |
| `VIBE_REQUIRE_INVITE` | 关 | 开启后注册必须带白名单邀请码 |
| `VIBE_INVITE_CODES` | 空 | 邀请码白名单，逗号分隔 |
| `VIBE_IDENTITY_MODE` | `both` | `sso`=只认主站登录；`local`=只认活动内注册；`both`=都行 |
| `VIBE_SSO_SECRET` | 空 | 与主站共享的票据验签密钥（生产必配）；验 `v1.<payload>.<sig>` 票 |
| `VIBE_SSO_MOCK` | 非 prod 为 true | 是否接受 `mock:<主站id>:<昵称>` 联调票；生产必须关 |

关键行为：

- 身份是 HMAC 签名 token（12h 过期），不是可以用字符串冒充的 `dev:<id>`
- 投票只标记可疑、不当场拦；命中 `DEVICE_CLUSTER` / `COPY_COMMENT` 等信号进 `GET /admin/risk`，可 `POST /admin/investments/{id}/exclude` 一键剔除（钱退回、票移出榜单）
- 分享发钞两段式：`POST /share/intents` 拿凭证 → `POST /share/claims` 核销，同一张不能重放
- 限流按动作分类，超限 `429` + `Retry-After`；**内存实现，多 worker 前必须换 Redis**
- 后台每个改状态的写操作都进 `GET /admin/audit`

## 端口与路径

| 项 | 值 |
| --- | --- |
| api | `127.0.0.1:4317` |
| web dev | `127.0.0.1:4318`，base `/vibe/` |
| 生产页面 | `https://linkgen.cc/vibe/` |
| 生产接口 | 同域 `/api/v1/events/{eventId}`，nginx 反代到 4317 |

## 部署（前后端分开发布）

```nginx
location /vibe/        { alias /var/www/linkgen/vibe/; try_files $uri $uri/ /vibe/index.html; }
location /api/v1/events/ { proxy_pass http://127.0.0.1:4317; }
location /media/       { proxy_pass http://127.0.0.1:4317; }
```

- 前端：`npm run build` 出 `dist/`，静态托管即可
- 后端：`uvicorn app.main:app --workers 1`（**内存存储阶段只能单进程**）

## 红线

- 内存存储阶段 `--workers 1`，多进程各记一份账；重启即清零，接库前不要在线运营。
- 系统时间必须准，锁仓/截止/放榜全靠它；本地演练用 `VIBE_CLOCK`，生产禁止。
- 公开接口不返回票数、金额、`rejectReason`、`haltedReason`。
- 演示地址只收 http/https；`/media` 是本地盘，上线换 COS/OSS。
- 前端视觉与交互代码来自原型，改动前先确认是否只在本地覆盖，避免无谓重写。
- 生产必须 `VIBE_ENV=prod` + `VIBE_SESSION_SECRET`，且 `VIBE_ALLOW_DEV_TOKENS` 不能是开的——否则任何人都能冒充账号投票。

## 待确认（外部拍板，不阻塞主流程）

1. 主站身份校验方式（CloudBase JWT 验签 vs 校验接口；`web_accounts.id` 还是 `users.openid`）——适配层已就位，只差真票源
2. 同一作品能否重复投票（`VIBE_ONCE_PER_WORK`，默认禁止）
3. 奖金总额与发放方式（直充 / 兑换码）、开票口径
4. 数据库选型与部署地（国内备案 vs 香港/海外兜底）
5. 是否允许 HTML/ZIP 形态投稿
6. 体验金 ¥128 还是 ¥58
7. 同分排序与并列名次处理
