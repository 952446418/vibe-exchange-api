"""安全与防作弊能力。

- tokens：活动会话签名令牌（HMAC-SHA256，自带过期）
- ratelimit：进程内滑动窗口限流
- context：请求上下文（IP 哈希、设备指纹、UA、requestId）
- risk：投票可疑信号打分，命中即标记，结算时可一键剔除
"""
