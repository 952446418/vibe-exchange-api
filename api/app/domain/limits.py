"""接口限流额度：默认值在代码里，运营后台可改，改完 10 秒内生效。

为什么允许后台改：开投当天流量和预想差很远是常态——压测给的额度可能太紧（正常用户被挡）
或太松（脚本刷得动）。让运营自己调，比让开发改环境变量重启快得多。

为什么窗口不开放改：窗口和额度是一套口径，单独改窗口会把「每分钟」悄悄变成「每五分钟」，
审计和事后复盘的结论就对不上了；窗口固定在 `security/ratelimit.py`，这里只调次数。

键名同时给两端用：
- `security/ratelimit.py` 读 read/auth/invest/... 与 ipTotal
- `security/signup.py` 读 signup*（这三个维度乘两个场景）
"""

from __future__ import annotations

import json
import os
import time

from app.store import store

SETTINGS_KEY = "limits"
_TTL = 10.0
_cache: tuple[float, dict[str, int]] | None = None

# 键: (默认值, 下限, 上限)
# 默认值与 `security/ratelimit.py` 的 RULES、`security/signup.py` 写死值保持一致
FIELDS: dict[str, tuple[int, int, int]] = {
    "read": (180, 10, 100000),
    "auth": (30, 5, 100000),
    "invest": (20, 2, 100000),
    "reallocate": (10, 1, 100000),
    "review": (6, 1, 100000),
    "work": (10, 1, 100000),
    "upload": (10, 1, 100000),
    "share": (10, 1, 100000),
    "admin": (120, 10, 100000),
    "ipTotal": (600, 10, 1000000),
    "signupEmailIp": (10, 1, 10000),
    "signupEmailNet": (40, 1, 100000),
    "signupEmailDevice": (3, 1, 1000),
    "signupGuestIp": (20, 1, 10000),
    "signupGuestNet": (60, 1, 100000),
    "signupGuestDevice": (3, 1, 1000),
    "signupAlertPerHour": (500, 1, 1000000),
    # 同一邮箱的登录尝试上限（15 分钟窗口）：防「换 IP 慢慢试密码」
    "loginEmail": (10, 3, 1000),
    # 找回密码：同一邮箱 1 小时最多要 5 次码（防拿别人邮箱刷信、烧 Resend 额度）
    "resetEmail": (5, 1, 100),
    # 同一 IP 1 小时最多 20 次（正常用户不会反复点，脚本换邮箱刷才会）
    "resetIp": (20, 1, 1000),
}

ENV_NAMES: dict[str, str] = {
    "signupEmailIp": "VIBE_SIGNUP_EMAIL_IP",
    "signupEmailNet": "VIBE_SIGNUP_EMAIL_NET",
    "signupEmailDevice": "VIBE_SIGNUP_EMAIL_DEVICE",
    "signupGuestIp": "VIBE_SIGNUP_GUEST_IP",
    "signupGuestNet": "VIBE_SIGNUP_GUEST_NET",
    "signupGuestDevice": "VIBE_SIGNUP_GUEST_DEVICE",
    "signupAlertPerHour": "VIBE_SIGNUP_ALERT_PER_HOUR",
}


def defaults() -> dict[str, int]:
    """代码默认值；开号相关的那几个允许 env 覆盖（运维兜底手段保留）。"""
    merged = {name: value for name, (value, _, _) in FIELDS.items()}
    for name, env in ENV_NAMES.items():
        raw = os.getenv(env, "").strip()
        if not raw:
            continue
        try:
            number = int(raw)
        except ValueError:
            continue
        if FIELDS[name][1] <= number <= FIELDS[name][2]:
            merged[name] = number
    return merged


def _read_raw() -> str | None:
    try:
        return store.get_setting(SETTINGS_KEY)
    except Exception:  # noqa: BLE001 - 读不到就用默认值，别把限流本身搞挂
        return None


def _load() -> dict[str, int]:
    merged = defaults()
    raw = _read_raw()
    if not raw:
        return merged
    try:
        saved = json.loads(raw)
    except ValueError:
        return merged
    if not isinstance(saved, dict):
        return merged
    for name, (_, low, high) in FIELDS.items():
        value = saved.get(name)
        if isinstance(value, int) and low <= value <= high:
            merged[name] = value
    return merged


def current() -> dict[str, int]:
    global _cache
    if _cache is not None and time.monotonic() - _cache[0] < _TTL:
        return dict(_cache[1])
    value = _load()
    _cache = (time.monotonic(), value)
    return dict(value)


def overridden() -> bool:
    return bool(_read_raw())


def get(name: str) -> int:
    return current()[name]


def apply(changes: dict[str, object | None]) -> dict[str, int]:
    """覆盖若干额度；传 None 表示回落到默认值。"""
    merged = current()
    for name, value in changes.items():
        if name not in FIELDS:
            raise KeyError(name)
        if value is None:
            merged[name] = defaults()[name]
            continue
        number = int(value)  # type: ignore[arg-type]
        _, low, high = FIELDS[name]
        if not low <= number <= high:
            raise ValueError(f"{name} 必须在 {low}–{high} 之间")
        merged[name] = number

    store.put_setting(
        SETTINGS_KEY, json.dumps(merged, ensure_ascii=False, sort_keys=True)
    )
    global _cache
    _cache = None
    return merged


def reset() -> dict[str, int]:
    store.delete_setting(SETTINGS_KEY)
    global _cache
    _cache = None
    return current()


def invalidate() -> None:
    """测试用：丢掉进程内缓存。"""
    global _cache
    _cache = None
