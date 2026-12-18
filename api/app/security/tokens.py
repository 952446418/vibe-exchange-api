"""活动会话令牌：HMAC-SHA256 签名，自带过期，客户端无法伪造。

格式：`v1.<b64url(payload)>.<b64url(hmac)>`
payload：`{"sub": accountId, "adm": bool, "iat": int, "exp": int, "ver": 1}`

为什么不直接信 `Bearer dev:<id>`：那样任何人改一个字符串就能冒充任意账号投票，
活动一开就能被刷穿。签名令牌把「谁是谁」这件事钉死在服务端密钥上。
接主站后只是把「签发入口」换成主站校验，令牌格式与校验逻辑不动。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from app.errors import need_login

VERSION = "v1"
DEFAULT_TTL = 12 * 3600
MAX_TTL = 7 * 24 * 3600
DEFAULT_ADMIN_TTL_HOURS = 12

_DEV_SECRET = "dev-only-insecure-session-secret"


def env_name() -> str:
    return os.getenv("VIBE_ENV", "dev").strip().lower() or "dev"


def is_prod() -> bool:
    return env_name() in {"prod", "production"}


def dev_tokens_allowed() -> bool:
    """`dev:<accountId>` 只在开发/测试环境可用，生产必须关掉。"""
    raw = os.getenv("VIBE_ALLOW_DEV_TOKENS")
    if raw is not None and raw.strip():
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return not is_prod()


def secret() -> bytes:
    raw = os.getenv("VIBE_SESSION_SECRET", "").strip()
    if raw:
        return raw.encode()
    if is_prod():
        raise RuntimeError("生产环境必须配置 VIBE_SESSION_SECRET，否则令牌可被伪造")
    return _DEV_SECRET.encode()


def assert_configured() -> str | None:
    """启动自检：返回需要打日志的告警，配置错误直接抛。"""
    secret()
    if dev_tokens_allowed():
        return "VIBE_ALLOW_DEV_TOKENS 处于开启状态：任何人可用 dev:<id> 冒充账号，上线前必须关闭"
    return None


def admin_kid() -> str:
    """运营密钥的短指纹，写进后台令牌。

    为什么要这一层：令牌本身 12 小时不可撤销，密钥一旦泄露或换了人，
    旧令牌还能一直用到自然过期。把「签发时的密钥指纹」签进令牌，
    轮换 VIBE_ADMIN_SECRET 就等于让所有旧令牌立刻作废，不用重启也不用黑名单。
    """
    raw = os.getenv("VIBE_ADMIN_SECRET", "").strip()
    if not raw:
        return ""
    return hashlib.sha256(raw.encode()).hexdigest()[:10]


def admin_ttl_seconds() -> int:
    """后台令牌有效期：默认 12 小时，可用 VIBE_ADMIN_TTL_HOURS 缩短。"""
    raw = os.getenv("VIBE_ADMIN_TTL_HOURS", "").strip()
    try:
        hours = float(raw) if raw else DEFAULT_ADMIN_TTL_HOURS
    except ValueError:
        hours = DEFAULT_ADMIN_TTL_HOURS
    return max(300, min(int(hours * 3600), MAX_TTL))


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def _sign(payload: str) -> str:
    return _b64(hmac.new(secret(), payload.encode(), hashlib.sha256).digest())


def issue(
    account_id: str,
    *,
    admin: bool = False,
    ttl: int = DEFAULT_TTL,
    name: str | None = None,
    role: str | None = None,
    admin_id: str | None = None,
    claims: dict[str, Any] | None = None,
) -> tuple[str, int]:
    """签发令牌，返回 (token, 过期时间戳)。

    `name` 只给后台令牌用：同一个运营密钥多人共用，审计里需要分清是谁动的手。
    名字只是「自称」，跟着令牌走，改不了历史记录。
    `claims` 给调用方补附加声明（目前只有 `pwd`：签发时用户的密码版本）。
    """
    now_ts = int(time.time())
    ttl = max(60, min(int(ttl), MAX_TTL))
    payload = {
        "sub": account_id,
        "adm": bool(admin),
        "iat": now_ts,
        "exp": now_ts + ttl,
        "ver": 1,
    }
    if admin:
        payload["adm_kid"] = admin_kid()
        # owner=超级管理员 / ops=运营；密钥登录视为 owner（兜底入口只给超管）
        payload["adm_role"] = role or "owner"
        if admin_id:
            # 账号令牌：每次请求回查这行是否还在、是否被停用，停用即刻失效
            payload["adm_aid"] = admin_id
        if name:
            payload["adm_name"] = name.strip()[:24]
    if claims:
        payload.update({k: v for k, v in claims.items() if v is not None and k not in {"sub", "exp", "ver"}})
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    return f"{VERSION}.{body}.{_sign(body)}", payload["exp"]


def verify(token: str) -> dict[str, Any]:
    return verify_with(token, secret())


def verify_with(token: str, key: bytes) -> dict[str, Any]:
    """用指定密钥验签：活动 token 用本仓密钥，主站 ticket 用共享密钥。"""
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != VERSION:
        raise need_login()
    body, signature = parts[1], parts[2]
    expected = _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, signature):
        raise need_login()
    try:
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        raise need_login() from None
    if not isinstance(payload, dict) or payload.get("ver") != 1:
        raise need_login()
    if int(payload.get("exp", 0)) <= int(time.time()):
        raise need_login()
    if not str(payload.get("sub") or "").strip():
        raise need_login()
    return payload
