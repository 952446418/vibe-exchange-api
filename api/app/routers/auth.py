"""用户与登录。

分工（很重要）：
- **用户是我们自己的**：`users` 里的 uid 是全站主键，余额、持仓、投票、行为都挂在它下面
- **登录可以是别人的**：主站统一登录只负责证明「你是你」，证明完就在 `user_identities`
  里写下 `linkgen:<主站id> → 我们的 uid`，之后每次请求认我们自己的 uid，不必再问主站

三个入口：
- `POST /auth/sso`：主站票据换活动 token（首次自动开号，之后自动认出来）
- `POST /auth/register`：活动内注册（私有化部署 / 联调时用，可用 `VIBE_IDENTITY_MODE` 关掉）
- `POST /auth/bind`：已登录用户把主站身份绑上来；若该主站身份已有旧账号，自动合并去重
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from app.deps import (
    API_PREFIX,
    DEMO_ACCOUNT_ID,
    ERROR_RESPONSES,
    AccountDep,
    bearer_scheme,
    require_event,
)
from app.errors import forbidden, invalid, need_login
from app.models import AccountRecord, AuditRecord
from app.schemas import (
    BindRequest,
    Envelope,
    RegisterRequest,
    Session,
    SsoLoginRequest,
    UserProfile,
)
from app.security import sso, tokens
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

MODES = {"sso", "local", "both"}


def identity_mode() -> str:
    """sso=只认主站；local=只认活动内注册；both=都行。"""
    mode = os.getenv("VIBE_IDENTITY_MODE", "both").strip().lower()
    return mode if mode in MODES else "both"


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


def _require_invite(code: str) -> None:
    """默认不强制邀请码（还没有合法码源），打开 `VIBE_REQUIRE_INVITE` 才校验白名单。"""
    if os.getenv("VIBE_REQUIRE_INVITE", "").strip().lower() not in {"1", "true", "yes", "on"}:
        return
    allowed = {
        item.strip() for item in os.getenv("VIBE_INVITE_CODES", "").split(",") if item.strip()
    }
    if not code.strip() or code.strip() not in allowed:
        raise forbidden("邀请码无效，请联系活动发起人")


def _audit(ctx: CtxDep, *, action: str, actor: str, target: str | None, detail: str | None) -> None:
    store.add_audit(
        AuditRecord(
            auditId=str(uuid.uuid4()),
            action=action,
            actorId=actor,
            target=target,
            outcome="ok",
            detail=detail,
            ipHash=ctx.ipHash,
            deviceId=ctx.deviceId,
            userAgent=ctx.userAgent,
            requestId=ctx.requestId,
            createdAt=datetime.now(tz=timezone.utc).isoformat().replace("+00:00", "Z"),
        )
    )


@router.post(
    "/auth/session",
    response_model=Envelope[Session],
    summary="进活动：带旧 token 就续签，没有就按身份模式开号",
)
def auth_session(
    ctx: CtxDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> Envelope[Session]:
    """前端「一键进入活动」的唯一入口。

    三种情况：
    1. 带了有效活动 token → 续签，认回原来的账号（刷新页面/换 tab 不丢身份）
    2. 没带或带了个过期的 → `VIBE_IDENTITY_MODE=sso` 要求去主站登录；
       `local`/`both` 则按设备开一个本地账号，让活动页在没接主站时也能自闭环
    3. 同一台设备上只开过一个本地账号 → 直接复用，不每次点开都新增账号
    """
    limiter.hit("auth", account_id=None, ip_hash=ctx.ipHash)
    token = credentials.credentials.strip() if credentials else ""
    if token.startswith("dev:") or token == "demo":
        # 开发/联调态：dev token 也允许续签成正式签名 token（生产这两个开关都是关的）
        if tokens.dev_tokens_allowed():
            dev_id = DEMO_ACCOUNT_ID if token == "demo" else token[4:].strip()
            if dev_id:
                account = store.account(
                    dev_id, None, device_id=ctx.deviceId, ip_hash=ctx.ipHash
                )
                store.touch_user(account.accountId)
                return Envelope(data=_session(account))
    if token:
        try:
            claims = tokens.verify(token)
        except Exception:  # 过期/被改/换过密钥：当作没登录，走下面的兜底
            claims = None
        if claims:
            account = store.account(
                str(claims["sub"]), None, device_id=ctx.deviceId, ip_hash=ctx.ipHash
            )
            store.touch_user(account.accountId)
            return Envelope(data=_session(account))
        if identity_mode() == "sso":
            raise need_login()

    if identity_mode() == "sso":
        raise need_login()

    device_id = (ctx.deviceId or "").strip()[:64] or None
    if device_id:
        known = store.accounts_on_device(device_id)
        if len(known) == 1:
            account = store.account(
                next(iter(known)), None, device_id=device_id, ip_hash=ctx.ipHash
            )
            store.touch_user(account.accountId)
            return Envelope(data=_session(account))

    flags = assess_registration(device_id=device_id, ip_hash=ctx.ipHash, store=store)
    account = store.ensure_user(
        nickname=f"投资人{uuid.uuid4().hex[:4]}",
        source="local",
        device_id=device_id,
        ip_hash=ctx.ipHash,
    )
    if flags:
        account = store.account(
            account.accountId, None, device_id=device_id, ip_hash=ctx.ipHash
        )
        store.add_flags(account.accountId, flags)
        account = store.account(account.accountId)
    store.add_event(account.accountId, "user.register", payload={"source": "session"}, ctx=ctx)
    _audit(
        ctx,
        action="user.register",
        actor=account.accountId,
        target=device_id,
        detail="一键进入活动，按设备开本地账号",
    )
    return Envelope(data=_session(account))


@router.post("/auth/sso", response_model=Envelope[Session], summary="主站票据换活动 token（首次自动开号）")
def sso_login(payload: SsoLoginRequest, ctx: CtxDep) -> Envelope[Session]:
    limiter.hit("auth", account_id=None, ip_hash=ctx.ipHash)
    if identity_mode() == "local":
        raise forbidden("当前活动只支持活动内注册，不接受主站登录")

    identity = sso.verify_ticket(payload.ticket)
    uid = store.uid_for_identity(identity.provider, identity.externalId)

    if uid is None:
        account = store.ensure_user(
            nickname=identity.nickname,
            source="sso",
            device_id=ctx.deviceId,
            ip_hash=ctx.ipHash,
            avatar_url=identity.avatarUrl,
        )
        store.bind_identity(
            account.accountId, identity.provider, identity.externalId, identity.nickname
        )
        store.add_event(account.accountId, "user.register", payload={"source": "sso"}, ctx=ctx)
        _audit(
            ctx,
            action="user.register",
            actor=account.accountId,
            target=identity.provider,
            detail="主站统一登录首次进入，自动开号",
        )
    else:
        account = store.account(
            uid,
            identity.nickname,
            device_id=ctx.deviceId,
            ip_hash=ctx.ipHash,
            source="sso",
            avatar_url=identity.avatarUrl,
        )
        store.bind_identity(uid, identity.provider, identity.externalId, identity.nickname)
        store.add_event(uid, "user.login", payload={"source": "sso"}, ctx=ctx)

    store.touch_user(account.accountId)
    return Envelope(data=_session(account))


@router.post("/auth/bind", response_model=Envelope[Session], summary="把主站身份绑到当前用户（自动合并旧号）")
def bind_identity(payload: BindRequest, account: AccountDep, ctx: CtxDep) -> Envelope[Session]:
    """典型场景：先本地注册投了票，后来用主站账号登录。

    处理原则：**保留当前 uid**（免得刚发的 token 失效），把同一个主站身份下的旧账号
    合并进来——持仓、投票、评语、发钞记录全迁移，余额只保留一份初始 3 张。
    """
    limiter.hit("auth", account_id=account.accountId, ip_hash=ctx.ipHash)
    identity = sso.verify_ticket(payload.ticket)

    existing_uid = store.uid_for_identity(identity.provider, identity.externalId)
    if existing_uid and existing_uid != account.accountId:
        store.merge_users(keep_uid=account.accountId, drop_uid=existing_uid)
        store.add_event(
            account.accountId,
            "user.merge",
            payload={"mergedFrom": existing_uid, "provider": identity.provider},
            ctx=ctx,
        )
        _audit(
            ctx,
            action="user.merge",
            actor=account.accountId,
            target=existing_uid,
            detail="同主站身份的旧账号已合并，余额去重",
        )

    store.bind_identity(
        account.accountId, identity.provider, identity.externalId, identity.nickname
    )
    store.touch_user(account.accountId)
    return Envelope(data=_session(store.account(account.accountId)))


@router.post("/auth/register", response_model=Envelope[Session], summary="活动内注册（领 3 张）")
def register(payload: RegisterRequest, ctx: CtxDep) -> Envelope[Session]:
    limiter.hit("auth", account_id=None, ip_hash=ctx.ipHash)
    if identity_mode() == "sso":
        raise forbidden("正式活动请用 LinkGen 主站账号登录")
    _require_invite(payload.inviteCode)

    nickname = payload.nickname.strip()[:16]
    if len(nickname) < 2:
        raise invalid("昵称至少 2 个字")

    device_id = (payload.deviceId or ctx.deviceId or "").strip()[:64] or None
    flags = assess_registration(device_id=device_id, ip_hash=ctx.ipHash, store=store)

    account = store.ensure_user(
        nickname=nickname, source="local", device_id=device_id, ip_hash=ctx.ipHash
    )
    if flags:
        store.add_flags(account.accountId, flags)
        account = store.account(account.accountId)
    store.add_event(account.accountId, "user.register", payload={"source": "local"}, ctx=ctx)

    _audit(
        ctx,
        action="user.register",
        actor=account.accountId,
        target=device_id,
        detail="; ".join(FLAG_LABELS.get(flag, flag) for flag in flags) or "活动内注册",
    )
    return Envelope(data=_session(account))


@router.get("/me", response_model=Envelope[UserProfile], summary="我的资料与行为统计")
def me(account: AccountDep, ctx: CtxDep) -> Envelope[UserProfile]:
    limiter.hit("read", account_id=account.accountId, ip_hash=ctx.ipHash)
    store.touch_user(account.accountId)
    stats = store.user_stats(account.accountId)
    providers = sorted({row.provider for row in store.identities_of(account.accountId)})
    return Envelope(
        data=UserProfile(
            accountId=account.accountId,
            nickname=account.nickname,
            avatarUrl=account.avatarUrl,
            source=account.source,
            status=account.status,
            balance=account.balance,
            riskFlags=account.riskFlags,
            identities=providers,
            createdAt=account.createdAt,
            lastSeenAt=account.lastSeenAt,
            investedWorks=stats["investedWorks"],
            votesCast=stats["votesCast"],
            notesSpent=stats["notesSpent"],
            reviewsWritten=stats["reviewsWritten"],
            sharesClaimed=stats["sharesClaimed"],
            worksSubmitted=stats["worksSubmitted"],
        )
    )
