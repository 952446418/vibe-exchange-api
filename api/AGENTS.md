# AGENTS.md

给接手本仓库的人（和 AI）的操作约定。改代码前先读完这几条。

## 事实基线

- 后端：FastAPI + Pydantic v2，Python 3.11+。启动入口 `app.main:app`，默认端口 4317。
- 前端在另一个仓库（`samlaying/linkgen-vibe-demo` 的 `vibe/`），不在本仓库内，不要在这里改前端。
- 契约唯一来源是 `app/schemas.py` + 路由签名，产物是 `openapi.json`。**不要手写 openapi.json**。
- `reference/fastify-spec/` 是上一版 TS/Fastify 骨架，只读归档。参考逻辑可以看，别在里面改代码、也别把它接回运行链路。

## 改接口的固定动作

1. 改 `app/schemas.py` 或路由签名。
2. `python scripts/export_openapi.py` 重新生成 `openapi.json`。
3. `python -m pytest -q` 全绿。
4. 通知前端重跑 `npm run contract` 生成 `schema.d.ts`，并说明哪个字段变了。

任何一步没做，前端类型就会和实现漂移。

## 规则与结算

- 业务规则只写在 `app/domain/rules.py`，路由里不许内联 if 判断规则。
- 结算只写在 `app/domain/settlement.py`。**创作者权重 25/15/12/10/8 已经是占总奖金池的百分比，不要再乘 0.7**（上一版在这里错过一次，总和变成 0.49）。
- 结算输出只用比例，不出现金额；金额要等合作方定总额和发放方式。

## 数据与隐私

- 公开接口（`/market`、`/rankings`、`/works`、`/works/{id}`）不得返回票数、金额、`rejectReason`、`haltedReason`。
- 需要这些字段的只有后台接口，用 `WorkAdmin` 而不是 `Work`。
- 活动侧不存账号密码、不存第三方会话；**`accountId` 是我们自己的 uid**（`event_users.uid`），主站账号只是 `event_user_identities` 里的一条绑定。
- 身份相关的新代码一律走 `app/security/sso.py` 的适配层，不要在路由里直接解析主站票据。
- 合并账号只看 `store.merge_users()`：余额、额度、风控标记的去重规则都在那里，别在别处再写一遍。

## 错误码

- 业务错误一律 `raise invalid() / conflict() / forbidden() / not_found() / need_login() / closed()`，返回 `{ error: { code, message } }`。
- message 是给用户看的中文，前端直接展示，不要写英文或内部术语。
- 不要依赖 FastAPI 默认的 422 结构；参数模型故意放松校验，业务判断放在 rules 里，这样错误码才可控。

## 测试

- `tests/test_rules.py` 一条口径一个用例；`tests/test_settlement.py` 守住总账；`tests/test_api.py` 跑端到端链路。
- 新增规则必须同时加用例；改时间口径的用例用 `set_clock()` 拨表，不要 sleep。
- `conftest.py` 的 autouse fixture 会重置 store、runtime flags 和时钟，用例之间不要共享状态。
- 单测走 SQL 存储（内存 SQLite，`VIBE_STORE=sql`），所以「改了对象忘了落库」会直接失败；
  写用例时断言要读 `store.get_account / get_work / list_*`，不要指望手里那个对象是最新的。

## 部署红线

- 生产必须 `VIBE_STORE=sql` + `DATABASE_URL`（Postgres），多 worker 才安全；内存存储只用于本地演示。
- 限流多 worker 必须 `RATE_LIMIT_BACKEND=redis`，否则额度按 worker 数翻倍。
- 系统时间必须准，锁仓/截止/放榜全靠它；本地联调用 `VIBE_CLOCK`，生产不许开。
- `/media` 是本地盘，上线换 COS/OSS。
