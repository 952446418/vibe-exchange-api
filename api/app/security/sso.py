"""主站统一登录适配层：把「别人的登录态」翻译成「我们认得出的外部身份」。

设计原则：**只在这一层碰外部系统**。
活动侧自己的 `users` 表是主体，主站账号只是挂在上面的一条身份绑定记录
（`provider='linkgen', external_id=who.id`），所以：

- 每次请求不需要回调主站，认我们自己的 uid 就行
- 主站改域名、换签名方式、临时故障，都只影响这个文件
- 以后接第二个来源（微信、手机号、邀请码）也只是多一条 identity

两种票：
- 开发/联调：`mock:<主站id>:<昵称>`，仅非生产可用
- 生产：`v1.<payload>.<sig>`，用 `VIBE_SSO_SECRET` 与主站共享密钥验签，payload 里取 `sub` 作主站 id
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.errors import invalid
from app.security import tokens

PROVIDER = "linkgen"


@dataclass(frozen=True, slots=True)
class SsoIdentity:
    provider: str
    externalId: str
    nickname: str
    avatarUrl: str | None = None


def mock_allowed() -> bool:
    raw = os.getenv("VIBE_SSO_MOCK")
    if raw is not None and raw.strip():
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    return not tokens.is_prod()


def _shared_secret() -> bytes:
    raw = os.getenv("VIBE_SSO_SECRET", "").strip()
    if not raw:
        raise invalid("主站登录尚未配置共享密钥（VIBE_SSO_SECRET）", "SSO_NOT_CONFIGURED")
    return raw.encode()


def verify_ticket(ticket: str) -> SsoIdentity:
    ticket = (ticket or "").strip()
    if not ticket:
        raise invalid("缺少主站登录票据", "SSO_TICKET_MISSING")

    if ticket.startswith("mock:"):
        if not mock_allowed():
            raise invalid("生产环境不接受 mock 票据", "SSO_TICKET_INVALID")
        parts = ticket.split(":", 2)
        external_id = parts[1].strip() if len(parts) > 1 else ""
        if not external_id:
            raise invalid("mock 票据缺少主站账号 id", "SSO_TICKET_INVALID")
        nickname = parts[2].strip() if len(parts) > 2 else f"LinkGen用户{external_id[-4:]}"
        return SsoIdentity(provider=PROVIDER, externalId=external_id, nickname=nickname[:16])

    payload = tokens.verify_with(ticket, _shared_secret())
    external_id = str(payload["sub"])
    nickname = str(payload.get("nick") or f"LinkGen用户{external_id[-4:]}")[:16]
    avatar = payload.get("avatar")
    return SsoIdentity(
        provider=PROVIDER,
        externalId=external_id,
        nickname=nickname,
        avatarUrl=str(avatar) if avatar else None,
    )
