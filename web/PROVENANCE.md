# 前端来源说明

`web/` 的全部代码来自原型仓库，一次性导入后由本仓库维护，**不再跟随上游自动同步**。

| 项 | 值 |
| --- | --- |
| 上游仓库 | https://github.com/samlaying/linkgen-vibe-demo |
| 导入目录 | 上游 `vibe/` |
| 导入时 commit | `e7d7abb`（Publish standalone browser-only Vibe demo） |
| 导入日期 | 2026-12-17 |

## 导入后我们改了什么

1. `scripts/sync-contract.mjs`：契约来源从「外部仓库的 `src/contract.ts`」改为本仓 `contracts/openapi.json`。
2. 新增 `.env.example`，写明 `VITE_BROWSER_DEMO` 与 `VIBE_API_ORIGIN`。
3. `src/api/browser-demo.ts`：`market()` 假数据补一个 `phase: "voting"`（后端 `Market` 有 `phase` 字段，演示模式要对齐类型）。
4. 其余视觉、交互、路由代码**保持原样**，未做改动。

## 为什么不再同步

原型阶段到此为止：之后前端归本仓库维护。上游若继续迭代，需要时人工挑拣，不做自动合并——否则会退化成两份前端互相冲突。

上游原始 demo 仍可访问：https://samlaying.github.io/linkgen-vibe-demo/
