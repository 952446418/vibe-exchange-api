"""会话与注册。

两条路：
- `POST /auth/session`：已有凭证（开发期 dev token / 接主站后的主站 ticket）换活动 token
- `POST /auth/register`：主站登录未接通前，活动内自建账号（设备指纹 + 可选邀请码），
  保证「注册 → 领钞 → 投票 → 改投 → 放榜」整条链路能在本仓库自闭环演练

签发出去的 token 是 HMAC 签名并自带过期，客户端改不动，
后面所有写接口验签一次就能确定「这个账号是真的」。
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from app.deps import API_PREFIX, ERROR_RESPONSES, AccountDep, require_event
from app.errors import forbidden, invalid
from app.models import AccountRecord, AuditRecord
from app.schemas import Envelope, RegisterRequest, Session
from app.security import tokens
from app.security.context import CtxDep
from app.security.ratelimit import limiter
from app.security.risk import FLAG_LABELS, assess_registration
from app.store import store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["会话"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


def _utc(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _session(account: AccountRecord) -> Session:
    token, expires_at = tokens.issue(
        account.accountId, admin=account.accountId == "admin", ttl=tokens.DEFAULT_TTL
    )
    return Session(
        token=token,
        userId=account.accountId,
        nickname=account.nickname,
        balance=account.balance,
        expiresAt=_utc(expires_at),
    )


@router.post("/auth/session", response_model=Envelope[Session], summary="用已有身份换活动 token")
def auth_session(account: AccountDep, ctx: CtxDep) -> Envelope[Session]:
    limiter.hit("auth", account_id=account.accountId, ip_hash=ctx.ipHash)
    return Envelope(data=_session(account))


def _require_invite(code: str) -> None:
    """默认不强制邀请码（还没有合法码源），打开 `VIBE_REQUIRE_INVITE` 才校验白名单。"""
    if os.getenv("VIBE_REQUIRE_INVITE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return
    allowed = {
        item.strip() for item in os.getenv("VIBE_INVITE_CODES", "").split(",") if item.strip()
    }
    if not code.strip() or code.strip() not in allowed:
        raise forbidden("邀请码无效，请联系活动发起人")


@router.post("/auth/register", response_model=Envelope[Session], summary="活动内注册（领 3 张）")
def register(payload: RegisterRequest, ctx: CtxDep) -> Envelope[Session]:
    limiter.hit("auth", account_id=None, ip_hash=ctx.ipHash)
    _require_invite(payload.inviteCode)

    nickname = payload.nickname.strip()[:16]
    if len(nickname) < 2:
        raise invalid("昵称至少 2 个字")

    device_id = (payload.deviceId or ctx.deviceId or "").strip()[:64] or None
    flags = assess_registration(device_id=device_id, ip_hash=ctx.ipHash, store=store)

    account_id = f"lg-{uuid.uuid4().hex[:12]}"
    account = store.account(account_id, nickname, device_id=device_id, ip_hash=ctx.ipHash)
    account.riskFlags = flags

    store.add_audit(
        AuditRecord(
            auditId=str(uuid.uuid4()),
            action="account.register",
            actorId=account_id,
            target=device_id,
            outcome="ok",
            detail="; ".join(FLAG_LABELS.get(flag, flag) for flag in flags) or None,
            ipHash=ctx.ipHash,
            deviceId=device_id,
            userAgent=ctx.userAgent,
            requestId=ctx.requestId,
            createdAt=_utc(datetime.now(tz=timezone.utc).timestamp()),
        )
    )
    return Envelope(data=_session(account))
