"""进程内滑动窗口限流。

内存实现够用到接真实存储为止；多 worker 阶段必须换成 Redis 或网关限流，
否则每个进程各算一份额度（和内存账本一样，属于同一批「上线前必换」的东西）。
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass

from app.errors import rate_limited


@dataclass(frozen=True, slots=True)
class Rule:
    limit: int
    window: int
    label: str


# 按动作分类：普通读放开，写操作收紧，涉及发钞/上传的更紧
RULES: dict[str, Rule] = {
    "read": Rule(180, 60, "读取"),
    "auth": Rule(30, 300, "登录/注册"),
    "invest": Rule(20, 60, "投票"),
    "reallocate": Rule(10, 60, "改投"),
    "review": Rule(6, 60, "评语"),
    "work": Rule(10, 3600, "投稿/改稿"),
    "upload": Rule(10, 3600, "上传"),
    "share": Rule(10, 3600, "分享发钞"),
    "admin": Rule(120, 60, "后台"),
}

# 同一 IP 的总闸，防止换账号绕过单账号额度
IP_RULE = Rule(600, 60, "同 IP 总请求")


class WindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}

    def reset(self) -> None:
        self._hits.clear()

    def _allow(self, key: str, limit: int, window: int, stamp: float) -> tuple[bool, int]:
        bucket = self._hits.setdefault(key, deque())
        while bucket and stamp - bucket[0] >= window:
            bucket.popleft()
        if len(bucket) >= limit:
            retry = int(window - (stamp - bucket[0])) + 1
            return False, max(1, retry)
        bucket.append(stamp)
        return True, 0

    def hit(self, kind: str, *, account_id: str | None, ip_hash: str) -> None:
        """计数并校验；超限抛 429，带 Retry-After。"""
        rule = RULES.get(kind)
        if rule is None:
            return
        stamp = time.monotonic()
        ok, retry = self._allow(f"ip:{ip_hash}", IP_RULE.limit, IP_RULE.window, stamp)
        if not ok:
            raise rate_limited(retry, "请求过于频繁，请稍后再试")
        if account_id:
            ok, retry = self._allow(
                f"{kind}:{account_id}", rule.limit, rule.window, stamp
            )
            if not ok:
                raise rate_limited(retry, f"{rule.label}太频繁，请 {retry} 秒后再试")
            return
        ok, retry = self._allow(f"{kind}:ip:{ip_hash}", rule.limit, rule.window, stamp)
        if not ok:
            raise rate_limited(retry, f"{rule.label}太频繁，请 {retry} 秒后再试")

    def snapshot(self) -> dict[str, int]:
        return {key: len(bucket) for key, bucket in self._hits.items() if bucket}


limiter = WindowLimiter()
