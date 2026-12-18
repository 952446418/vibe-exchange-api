"""登录身份模式：sso=只认主站 / local=只认活动内注册 / both=都行。

原先是纯环境变量（`VIBE_IDENTITY_MODE`），改一次要登服务器改 `.env` 再重启 api——
开盘当天真出问题（比如主站票据接口抖到不可用、只认主站等于全员登不进来）时，
运营自己救不了，只能等人上机器。所以搬成设置表配置 + 后台开关：

- 有后台覆盖就用后台的，没有就回落到 `VIBE_IDENTITY_MODE`（不填按 both）；
- 10 秒进程内缓存，改完不用重启，最迟 10 秒生效；
- 只影响「新请求怎么判身份」，已签发的令牌不受影响（令牌里带 role/identity，
  不会因为切模式把人踢下线）。
"""

from __future__ import annotations

import json
import os
import time

from app.store import store

SETTINGS_KEY = "identity"
MODES = ("sso", "local", "both")
DEFAULT_MODE = "both"
_TTL = 10.0
_cache: tuple[float, str, bool, str] | None = None


def env_default() -> str:
    """环境变量兜底：非法值一律按 both，别把登录锁死。"""
    raw = os.getenv("VIBE_IDENTITY_MODE", DEFAULT_MODE).strip().lower()
    return raw if raw in MODES else DEFAULT_MODE


def _load() -> tuple[str, bool]:
    fallback = env_default()
    try:
        raw = store.get_setting(SETTINGS_KEY)
    except Exception:  # noqa: BLE001 - 读不到配置不能把登录打挂
        return fallback, False
    if not raw:
        return fallback, False
    try:
        saved = json.loads(raw)
    except ValueError:
        return fallback, False
    if not isinstance(saved, dict):
        return fallback, False
    mode = str(saved.get("mode") or "").strip().lower()
    if mode not in MODES:
        return fallback, False
    return mode, True


def current() -> str:
    global _cache
    fallback = env_default()
    # 缓存键带上环境变量值：测试里 monkeypatch 改 env 后不用手动清缓存
    if _cache is not None and time.monotonic() - _cache[0] < _TTL and _cache[3] == fallback:
        return _cache[1]
    mode, flagged = _load()
    _cache = (time.monotonic(), mode, flagged, fallback)
    return mode


def overridden() -> bool:
    global _cache
    if _cache is not None and time.monotonic() - _cache[0] < _TTL:
        return _cache[2]
    _, flagged = _load()
    return flagged


def save(mode: str | None) -> str:
    """写覆盖；传 None 表示清掉覆盖、回落到环境变量。"""
    if mode is not None:
        value = str(mode).strip().lower()
        if value not in MODES:
            raise ValueError(f"mode 只能是 {' / '.join(MODES)}")
        store.put_setting(SETTINGS_KEY, json.dumps({"mode": value}, ensure_ascii=False))
        invalidate()
        return value
    reset()
    return current()


def reset() -> None:
    store.delete_setting(SETTINGS_KEY)
    invalidate()


def invalidate() -> None:
    """丢掉进程内缓存（改配置后、以及测试之间）。"""
    global _cache
    _cache = None
