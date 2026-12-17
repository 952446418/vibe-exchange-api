"""开号限流：挡「一人多号薅初始票」。

为什么单独一层：`RULES["auth"]` 是 30 次/5 分钟，对登录够用，对开号太松——
每开一个号白送 300 票，脚本一分钟刷 30 个就能凭空造出 9000 票。

三层额度（都可用环境变量调，不改代码就能在开投当天放宽）：

| 维度 | 拦谁 | 默认 |
|---|---|---|
| 单 IP | 一台机器跑脚本 | 邮箱注册 10/时、游客开号 20/时 |
| 同网段（IPv4 /24、IPv6 /64） | 同一台云主机换 IP 继续刷 | 邮箱注册 40/时、游客开号 60/时 |
| 单设备 | 同一浏览器清 localStorage 重开 | 邮箱注册 3/时、游客开号 3/时 |

网段额度比单 IP 宽、又比总量窄，是为了不误伤公司/学校同一个出口 NAT 下的一群人。

另外每小时统计全站开号数，超过 `VIBE_SIGNUP_ALERT_PER_HOUR`（默认 500）只打告警不拦人——
真起量时要先看见，而不是把正常用户挡在门外。
"""

from __future__ import annotations

import logging

from app.errors import rate_limited
from app.security.ratelimit import limiter

logger = logging.getLogger("vibe.signup")

# 维度 → (环境变量名, 默认值)
_LIMITS: dict[str, dict[str, tuple[str, int]]] = {
    "email": {
        "ip": ("VIBE_SIGNUP_EMAIL_IP", 10),
        "net": ("VIBE_SIGNUP_EMAIL_NET", 40),
        "device": ("VIBE_SIGNUP_EMAIL_DEVICE", 3),
    },
    "guest": {
        "ip": ("VIBE_SIGNUP_GUEST_IP", 20),
        "net": ("VIBE_SIGNUP_GUEST_NET", 60),
        "device": ("VIBE_SIGNUP_GUEST_DEVICE", 3),
    },
}


def _int_env(name: str, default: int) -> int:
    import os

    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(1, int(raw))
    except ValueError:
        return default


def _window() -> int:
    return _int_env("VIBE_SIGNUP_WINDOW", 3600)


def check_signup(
    audience: str,
    *,
    ip_hash: str,
    ip_subnet: str,
    device_id: str | None,
) -> None:
    """在真正建号之前调用；超限抛 429，并说明还能等多久。

    audience：`email`（邮箱注册）或 `guest`（一键进入开游客号）。
    """
    spec = _LIMITS.get(audience)
    if spec is None:
        return
    window = _window()

    def deny(scope: str, retry: int) -> None:
        logger.warning(
            "开号被拦：audience=%s scope=%s ip=%s net=%s device=%s",
            audience,
            scope,
            ip_hash,
            ip_subnet,
            (device_id or "")[:12],
        )
        raise rate_limited(retry, "开号太频繁了，换正式登录方式，或稍后再试")

    ip_limit = _int_env(*spec["ip"])
    ok, retry = limiter.allowance(f"signup:{audience}:ip:{ip_hash}", ip_limit, window)
    if not ok:
        deny("ip", retry)

    net_limit = _int_env(*spec["net"])
    ok, retry = limiter.allowance(f"signup:{audience}:net:{ip_subnet}", net_limit, window)
    if not ok:
        deny("net", retry)

    if device_id:
        device_limit = _int_env(*spec["device"])
        ok, retry = limiter.allowance(
            f"signup:{audience}:dev:{device_id}", device_limit, window
        )
        if not ok:
            deny("device", retry)

    total = limiter.bump("signup:total", window)
    alert_at = _int_env("VIBE_SIGNUP_ALERT_PER_HOUR", 500)
    if total == alert_at + 1:  # 只在刚越过阈值那一次告警，别刷日志
        logger.warning(
            "最近 %s 秒内全站新开账号已达 %s 个，若非常规投放请检查是否被刷",
            window,
            total,
        )
