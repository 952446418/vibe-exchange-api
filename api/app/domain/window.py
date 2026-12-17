"""活动时间窗：env 给默认值，运营后台可覆盖，改完立即生效。

为什么不能只靠 env：`VIBE_OPENS_AT` 这类变量是启动时读进内存的，改一次要重启容器。
开盘前后（临时提前、故障推迟、锁仓刹车）都不适合重启，所以四个时间点支持写库覆盖：

- 默认值来自 `app.config.event_config`（仍可用 env 改）；
- 覆盖值存 `event_settings` 表里一行 JSON，键 `window`；
- 进程内缓存 10 秒：多 worker 下最多 10 秒全量对齐，后台改完不用重启。

`phase_at()` / `rankings_hidden_at()` 都从这里取时间，调用方无需改。
"""

from __future__ import annotations

import json
import time
from datetime import datetime

from app.config import CN, event_config
from app.store import store

# 对外字段名 → dataclass 字段名
FIELDS: dict[str, str] = {
    "opensAt": "opens_at",
    "reallocateUntil": "reallocate_until",
    "closeAt": "close_at",
    "awardsAt": "awards_at",
}

SETTINGS_KEY = "window"
_TTL = 10.0
_cache: tuple[float, dict[str, datetime]] | None = None


def _parse(value: str | datetime) -> datetime:
    parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=CN)


def defaults() -> dict[str, datetime]:
    return {name: getattr(event_config, field) for name, field in FIELDS.items()}


def _read_raw() -> str | None:
    """读覆盖值；库还没建表/连接抖动都当「没覆盖」，不能因为读配置把接口打挂。"""
    try:
        return store.get_setting(SETTINGS_KEY)
    except Exception:  # noqa: BLE001 - 配置读失败只降级，不影响主流程
        return None


def _load() -> dict[str, datetime]:
    merged = defaults()
    raw = _read_raw()
    if not raw:
        return merged
    try:
        saved = json.loads(raw)
    except ValueError:  # 脏数据当作没覆盖，不能因为一行 JSON 把活动打死
        return merged
    if isinstance(saved, dict):
        for name in FIELDS:
            value = saved.get(name)
            if isinstance(value, str) and value:
                try:
                    merged[name] = _parse(value)
                except ValueError:
                    continue
    return merged


def current() -> dict[str, datetime]:
    """当前生效的四个时间点（含缓存）。"""
    global _cache
    if _cache is not None and time.monotonic() - _cache[0] < _TTL:
        return dict(_cache[1])
    value = _load()
    _cache = (time.monotonic(), value)
    return dict(value)


def overridden() -> bool:
    return bool(_read_raw())


def apply(changes: dict[str, str | None]) -> dict[str, datetime]:
    """覆盖若干时间点；传 None 表示该字段回落到 env 默认值。

    校验：四个时间点必须严格递增，避免出现「锁仓早于开盘」这种不可解释的状态。
    """
    merged = current()
    for name, value in changes.items():
        if name not in FIELDS:
            raise KeyError(name)
        if value is None:
            merged[name] = getattr(event_config, FIELDS[name])
        else:
            merged[name] = _parse(value)
    ordered = [merged[name] for name in ("opensAt", "reallocateUntil", "closeAt", "awardsAt")]
    if ordered != sorted(ordered) or len(set(ordered)) != 4:
        raise ValueError("时间点必须严格递增：开盘 < 锁仓 < 截止 < 放榜")
    payload = {name: merged[name].isoformat() for name in FIELDS}
    store.put_setting(SETTINGS_KEY, json.dumps(payload, ensure_ascii=False, sort_keys=True))
    global _cache
    _cache = None
    return merged


def reset() -> dict[str, datetime]:
    """清掉覆盖，全部回落到 env。"""
    store.delete_setting(SETTINGS_KEY)
    global _cache
    _cache = None
    return current()


def invalidate() -> None:
    """测试用：丢掉进程内缓存。"""
    global _cache
    _cache = None
