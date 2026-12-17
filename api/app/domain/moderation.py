"""内容安全：评语与作品文案的轻量过滤。

口径不是「判定违规」，而是挡住几类一定会出事的文本：
- 导流联系方式：加微信 / vx / QQ / 电报群，活动页上出现就是拉人
- 刷票与代投黑话：直接把「刷票」「代投」挂在评语里，说明有人在拿活动做灰产
- 明显的粗俗辱骂：创作者和投资人都在公开页看到同一段字

只做「命中即拒」，不做替换、不做模糊匹配评分，误判成本比漏判高：
被挡的人会来问，挡不住的内容会挂在官网上。
"""

from __future__ import annotations

import re

from app.errors import invalid

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "联系方式导流",
        re.compile(
            r"(加\s*(微信|weixin|vx|v信|威信|qq|扣扣|telegram|tg|飞机))"
            r"|(vx\s*[:：]?\s*[a-z0-9_-]{4,})"
            r"|(扫\s*码\s*(进|加|入))"
            r"|(公众\s*号\s*[:：]?\s*[\w\u4e00-\u9fa5]{3,})",
            re.IGNORECASE,
        ),
    ),
    (
        "刷票或代投",
        re.compile(r"(刷\s*票)|(代\s*投)|(代\s*刷)|(买\s*票\s*群)|(投\s*票\s*器)"),
    ),
    (
        "粗俗辱骂",
        re.compile(r"(傻\s*[逼比屄b])|(操\s*你)|(死\s*全\s*家)|(n\s*m\s*s\s*l)", re.IGNORECASE),
    ),
)

MAX_LEN_COMMENT = 200
MAX_LEN_TITLE = 60
MAX_LEN_DESCRIPTION = 800


def scan(text: str) -> str | None:
    """命中则返回规则名，否则 None。"""
    raw = str(text or "")
    for label, pattern in _RULES:
        if pattern.search(raw):
            return label
    return None


def assert_clean(text: str, field: str = "内容") -> None:
    hit = scan(text)
    if hit:
        raise invalid(f"{field}里有不能公开的内容（{hit}），改一改再提交", "CONTENT_BLOCKED")


def assert_length(text: str, limit: int, field: str = "内容") -> None:
    size = len(str(text or "").strip())
    if size > limit:
        raise invalid(f"{field}最多 {limit} 字，现在是 {size} 字", "CONTENT_TOO_LONG")
