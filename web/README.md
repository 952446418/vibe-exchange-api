# Vibe 年度小赏前端

Node.js 24。主站继续使用仓库根目录的静态页面，活动源码和构建依赖集中在 vibe。线上部署前需要在发布流程中把 vibe/dist 的内容映射到 /vibe/，并把 /api/v1/events/ 转发到活动后端。当前仅完成本地接入。

## 本地启动

1. 在同级 vibe-exchange-api 仓库执行 npm ci 和 npm run dev，监听 127.0.0.1:4317。
2. 在本目录执行 npm ci 和 npm run dev。打开 http://127.0.0.1:4318/vibe/ 或 http://127.0.0.1:4318/vibe/#/hall。
3. Vite 默认转发活动 API 至本机后端。通过 VIBE_API_ORIGIN 指定其他开发代理目标。VITE_API_ORIGIN 可指定浏览器直连地址，服务端需允许对应来源。客户侧变量禁止存放密钥。

开发模式使用 Fastify 同路径模拟接口。前端只消费 HTTP 响应。主站身份、作品提交和注资写入尚未开放。投资弹层只核对输入。交易所首页按开盘状态预览。

## 创投流水和榜单

打开 http://127.0.0.1:4318/vibe/#/flow 。流水每 15 秒查询最近 50 笔，暂停后可恢复。手机点「活动榜单」切换视图，桌面并排展示。旧版 panel=flow 链接会跳到新页面。

每日北京时间 12:00 的榜单快照由 rankings 接口提供。board=main、investors、reviews、fun 对应作品、慧眼、神评和趣味。前 5 名是年度奖候选，前 10 名用于暂估眼光分。暂按每件命中的作品分别计算早鸟倍率后相加，最终口径和同分规则待确认。前端不从最新 50 笔推算排名。

board=awards 展示收盘公示。只有 awards 接口返回 published=true 才展示获奖名单。模拟服务默认未发布，尚未接入真实结算。

## 接口与目录

- npm run contract 从同级后端导出 OpenAPI 并生成 src/api/schema.d.ts。可用 VIBE_API_DIR 覆盖后端路径。生成文件需要随代码保存，独立构建无需读取后端仓库。
- npm run build 先编译检查，再生成 dist。npm run format 格式化源码。
- src/api 是接口访问层。src/features 分为首页、行情、挂牌大厅和作品。src/components 维护复用的控件和交互。src/styles 维护主题和动效。
- 游客可以浏览、搜索、打开作品链接。HashRouter 保留分类、查询和弹窗状态，服务端只需提供一个入口页。
