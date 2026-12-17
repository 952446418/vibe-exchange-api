# 活动后端协作约定

## 契约

- `src/contract.ts` 是唯一契约源。改接口先改它，再 `npm run contract > openapi.json`，前端用 `openapi-typescript` 重新生成类型；两边提交互相引用。
- 响应一律 `{ data }`，错误一律 `{ error: { code, message } }`，`message` 要能直接展示给用户。
- 新增错误码写进 `src/errors.ts`，不要临时抛裸 Error。

## 业务

- 规则校验集中在 `src/lib/rules.ts`，路由层不写规则判断；新规则必须配用例。
- 时间只用 `src/lib/clock.ts` 的 `now()`，禁止在业务里直接 `new Date()`，否则测试和演练拨不了表。
- 读写只走 `src/store/index.ts`，接数据库时替换这一层，路由和规则不动。
- 公开接口（market / works / rankings / feed / awards）不返回票数、金额、估值；票数只在 `admin/settlement` 出现。
- 百元大钞与 TokenPay 分账，禁止把体验金算进 `balance`。

## 交付

- 提交前必须 `npm run check && npm test`。
- 不提交密钥、cookie、真实用户数据；`.env` 不进仓库。
- 交付说明写清：能跑什么、哪些还是 mock、哪些接口待主站联调。
