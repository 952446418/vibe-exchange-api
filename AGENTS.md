# AGENTS.md（仓级约定）

前后端同仓。动手前先看这条，再看对应子目录的 `AGENTS.md`。

## 边界

- `web/` 前端、`api/` 后端，各自独立构建、独立发布，互不 import。
- `contracts/openapi.json` 是前后端唯一接口事实，由 `api/` 生成，`web/` 只读。**不要手改**。
- `reference/` 是只读归档，不参与运行，也不要往里加新代码。

## 改接口的固定动作

```bash
# 改 api/app/schemas.py 或路由
cd api && python scripts/export_openapi.py     # 生成 contracts/openapi.json
cd ../web && npm run contract                  # 生成 src/api/schema.d.ts
npm run check                                  # 类型必须过
cd ../api && python -m pytest -q               # 测试必须绿
```

四步缺一，前后端就开始漂。

## 分工细节

- 后端规范、规则口径、结算口径：见 `api/AGENTS.md`。
- 前端原本的约定：见 `web/AGENTS.md`（原型作者写的，仍然有效）。
- 前端来源与我们对它做的唯一改动：见 `web/PROVENANCE.md`。

## 不要做的事

- 不要在前端硬编码接口路径或字段名，一律走 `schema.d.ts` 生成的类型。
- 不要在 `api/` 里读 `web/` 的文件，反之亦然；需要共享的东西放 `contracts/`。
- 不要把票数、金额、审核字段加到公开接口的响应里。
- 不要开多个 uvicorn worker（内存存储阶段）。
