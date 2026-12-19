# 观猹（TokenPay）接入提示词 · 给创作者

> 适用：参加「2026 Vibe 年度小赏 · 观猹专项奖」的作品。
> 用法：报名时填好 **App URL** 与 **模型名**，把下面整段提示词连同这两个值粘给你写代码的 AI。
> 前提：**先报名、后接入**。App URL 登记后不能改，观猹按完整地址统计调用，换地址历史数据不会迁移。

---

## 一、可直接粘贴的提示词

```text
请给这个作品接入观猹 TokenPay，让它成为「2026 Vibe 年度小赏 · 观猹专项奖」的参评作品。
我的作品 App URL 是：<报名时填的 App URL，逐字一致>
作品固定使用的模型是：<报名时填的模型名>

必须满足以下约束，任何一条做不到请先告诉我要改哪里，不要自行放宽。

1) 授权拿 Key（PKCE，不要让用户手动粘贴 Key）
   - 生成 code_verifier（43–128 位随机串）和 S256 的 code_challenge。
   - 跳转授权页：
     https://tokendance.space/auth
       ?callback_url=<我方 HTTPS 回调地址>
       &code_challenge=<S256 challenge>
       &code_challenge_method=S256
       &key_name=<作品名，便于用户在观猹识别>
       &limit=<建议单人额度>
       &expiration=<建议有效期>
       &app_url=<我的作品 App URL>
   - callback_url 不能带 # 片段，线上必须 HTTPS。
   - 用户授权后回调里带 code；立刻（10 分钟内、且只能用一次）在服务端换 Key：
     POST https://tokendance.space/portal/api/v1/auth/keys
     body: {"code": "<code>", "code_verifier": "<verifier>", "code_challenge_method": "S256"}
     返回 {"key": "..."}
   - 如果我的作品站只能跑 HTTP：改用「无回调」模式（授权页不带 callback_url），让用户复制授权码粘到作品里，服务端再用同样的接口换 Key。

2) Key 的存放（硬性安全要求）
   - Key 只能存在服务端（加密存储或环境变量），永不写进前端 bundle、URL 参数、localStorage/sessionStorage、日志、埋点。
   - 每次调用模型时由服务端注入 Authorization，前端拿不到 Key。

3) 调模型（OpenAI 兼容）
   - Base URL: https://tokendance.space/gateway/v1
   - 每次请求都要带：
       Authorization: Bearer <用户 Key>
       X-App-URL: <我的作品 App URL，逐字一致，不要自动补斜杠或改大小写>
   - 模型写死为上面那个模型，界面上不提供模型切换入口；玩家问起就回答「本作品固定使用 XX 模型，保证所有人条件一致」。
   - 模型目录可用 GET https://tokendance.space/gateway/v1/models 核对名称。

4) 余额与报错的用户提示
   - 读取余额：GET https://tokendance.space/portal/api/v1/user/balance（单位微元，1 元 = 1,000,000）。
   - 调用失败时先看响应头 TokenDance-Recovery-Action，按值给不同提示：
       top_up_balance      → 余额不足：引导用户去观猹充值，新用户可领 ¥58 体验金
       reauthorize_api_key → 授权失效：引导用户重新授权（重走第 1 步）
       api_key_quota       → Key 额度用尽：提示额度上限，引导调整或换 Key
   - 不要把原始报错、Key、请求头整段显示给用户；只显示人话提示，详细日志写服务端但必须脱敏。

5) 界面要求
   - 首屏说明「AI 能力由 TokenDance 提供 · 模型 XX · 不可更换」，并给出「连接 Token 钱包」入口。
   - 未连接钱包时也能看到作品介绍，连接后才能调用 AI。
   - 不展示、不打印、不下发用户 Key。

6) 自测
   - 用一个小额度跑一次完整链路：授权 → 换 Key → 调一次模型 → 查余额和用量（GET https://tokendance.space/portal/api/v1/usage）→ 确认 X-App-URL 与报名地址一致。
   - 把「用量记录里能看到这次调用」作为接入成功的判定标准，而不是只看接口返回 200。
```

## 二、人话版检查清单（接入完自己过一遍）

- [ ] 报名时填的 App URL 与代码里 `X-App-URL` **完全一致**（含路径、末尾斜杠、大小写）
- [ ] 授权走 PKCE，用户不需要手动找 Key
- [ ] Key 只在服务端，浏览器 F12 里搜不到
- [ ] 模型写死，玩家不能切
- [ ] 余额不足 / 授权失效 / 额度用尽 三种错误各有对应提示
- [ ] 观猹后台能按我的 App URL 看到调用记录

## 三、常见坑

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 观猹后台看不到我的调用 | `X-App-URL` 与报名地址不完全一致 | 逐字对齐；地址已登记不能改，改代码去对齐地址 |
| 换 Key 报错 | 授权码超过 10 分钟或已用过 | 重新走一次授权 |
| 回调页 404 | `callback_url` 带了 `#`，或用了 HTTP | 用干净的 HTTPS 地址；HTTP 站改用无回调 + 粘贴授权码 |
| 用户说「没有余额」 | 钱包未充值 | 引导去观猹领 ¥58 体验金或充值 |
| 换地址后成绩清零 | 归因按完整地址，历史不迁移 | 报名前就把地址定死 |

## 四、口径提示

- **消耗不折算成票**：算力体验与百元大钞投票是两套系统，互不影响主赛道排名。
- 评奖按**有效调用次数**还是**消耗金额**、以及**创作者自测消耗是否计入**，以主办方与观猹最终公示为准——本文件不预设，避免给出与最终规则冲突的承诺。
