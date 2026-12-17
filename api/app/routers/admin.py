"""运营后台：审核队列、作品过审、评语隐藏、活动开关、结算预览、审计与风控。

后台每个会改变对外状态的写操作都要留审计：谁、什么时候、从哪个 IP/设备、做了什么。
活动只有三天结算窗口，事后追不了就只能认，所以留痕放在写操作里，不靠日志兜底。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query

from app.config import phase_at, runtime_flags
from app.deps import API_PREFIX, ERROR_RESPONSES, AdminDep, require_event
from app.domain.clock import iso, now
from app.errors import not_found
from app.models import AuditRecord
from app.schemas import (
    AdminReviewQueue,
    AuditPage,
    AuditRow,
    Envelope,
    EventConfigOut,
    EventPatchRequest,
    ExcludeInvestmentRequest,
    ModerationRequest,
    ModerationResult,
    RiskPage,
    RiskRow,
    Settlement,
    UserEventPage,
    UserEventRow,
    UserPage,
    UserRow,
    WorkDecisionRequest,
    WorkDecisionResult,
)
from app.security.context import CtxDep
from app.security.ratelimit import limiter
from app.services import current_settlement
from app.store import admin_work, review_row, store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["后台"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


def _audit(
    ctx: CtxDep,
    admin,
    *,
    action: str,
    target: str | None = None,
    detail: str | None = None,
    outcome: str = "ok",
) -> None:
    store.add_audit(
        AuditRecord(
            auditId=str(uuid.uuid4()),
            action=action,
            actorId=admin.accountId,
            target=target,
            outcome=outcome,  # type: ignore[arg-type]
            detail=detail,
            ipHash=ctx.ipHash,
            deviceId=ctx.deviceId,
            userAgent=ctx.userAgent,
            requestId=ctx.requestId,
            createdAt=iso(now()),
        )
    )


@router.get("/admin/reviews", response_model=Envelope[AdminReviewQueue], summary="审核队列：挂牌 + 评语")
def review_queue(admin: AdminDep, ctx: CtxDep) -> Envelope[AdminReviewQueue]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    pending = [admin_work(work) for work in store.works.values() if work.status == "pending"]
    reviews = [review_row(row, store.works, store.accounts) for row in store.reviews][:50]
    return Envelope(data=AdminReviewQueue(works=pending, reviews=reviews))


@router.post("/admin/works/{workId}/review", response_model=Envelope[WorkDecisionResult], summary="作品过审 / 驳回")
def decide_work(
    workId: str, payload: WorkDecisionRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[WorkDecisionResult]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = store.works.get(workId)
    if record is None:
        raise not_found("作品不存在")
    before = record.status
    record.status = "listed" if payload.approve else "rejected"
    record.rejectReason = None if payload.approve else (payload.reason or "内容不合规")
    _audit(
        ctx,
        admin,
        action="work.decide",
        target=workId,
        detail=f"{before} -> {record.status}：{record.rejectReason or '通过'}",
    )
    return Envelope(data=WorkDecisionResult(workId=record.workId, status=record.status))


@router.post("/admin/reviews/{reviewId}", response_model=Envelope[ModerationResult], summary="评语隐藏 / 恢复")
def moderate_review(
    reviewId: str, payload: ModerationRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[ModerationResult]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = next((row for row in store.reviews if row.reviewId == reviewId), None)
    if record is None:
        raise not_found("评语不存在")
    record.status = "published" if payload.action == "restore" else "hidden"
    _audit(ctx, admin, action=f"review.{payload.action}", target=reviewId, detail=record.comment[:40])
    return Envelope(data=ModerationResult(reviewId=record.reviewId, status=record.status))


@router.patch("/admin/event", response_model=Envelope[EventConfigOut], summary="活动配置（开关盘 / 放榜 / 播报文案）")
def patch_event(payload: EventPatchRequest, admin: AdminDep, ctx: CtxDep) -> Envelope[EventConfigOut]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    changes: list[str] = []
    if payload.tradingEnabled is not None:
        runtime_flags.trading_enabled = payload.tradingEnabled
        changes.append(f"tradingEnabled={payload.tradingEnabled}")
    if payload.awardsPublished is not None:
        runtime_flags.awards_published = payload.awardsPublished
        changes.append(f"awardsPublished={payload.awardsPublished}")
    if payload.headline is not None:
        runtime_flags.headline = payload.headline
        changes.append(f"headline={payload.headline}")
    if payload.pickOfTheDay is not None:
        runtime_flags.pick_of_the_day = payload.pickOfTheDay
        changes.append(f"pickOfTheDay={payload.pickOfTheDay}")
    if changes:
        _audit(ctx, admin, action="event.configure", target=None, detail="; ".join(changes))
    return Envelope(
        data=EventConfigOut(
            tradingEnabled=runtime_flags.trading_enabled,
            awardsPublished=runtime_flags.awards_published,
            headline=runtime_flags.headline,
            pickOfTheDay=runtime_flags.pick_of_the_day,
            phase=phase_at(now()),
        )
    )


@router.get("/admin/settlement", response_model=Envelope[Settlement], summary="结算预览（只出比例，不出金额）")
def preview_settlement(admin: AdminDep, ctx: CtxDep) -> Envelope[Settlement]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    return Envelope(data=current_settlement())


@router.get("/admin/audit", response_model=Envelope[AuditPage], summary="审计流水")
def audit_page(
    admin: AdminDep,
    ctx: CtxDep,
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None, description="按动作过滤，如 work.decide"),
) -> Envelope[AuditPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = store.audit_page(limit=limit, action=action)
    return Envelope(
        data=AuditPage(
            items=[
                AuditRow(
                    auditId=row.auditId,
                    action=row.action,
                    actorId=row.actorId,
                    target=row.target,
                    outcome=row.outcome,
                    detail=row.detail,
                    ipHash=row.ipHash,
                    deviceId=row.deviceId,
                    requestId=row.requestId,
                    createdAt=row.createdAt,
                )
                for row in rows
            ],
            total=len(store.audit),
        )
    )


@router.get("/admin/risk", response_model=Envelope[RiskPage], summary="可疑投票（命中风控信号）")
def risk_page(
    admin: AdminDep,
    ctx: CtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> Envelope[RiskPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = [inv for inv in store.investments if inv.flags]
    return Envelope(
        data=RiskPage(
            items=[
                RiskRow(
                    investmentId=inv.investmentId,
                    accountId=inv.accountId,
                    workId=inv.workId,
                    amount=inv.amount,
                    status=inv.status,
                    flags=inv.flags,
                    ipHash=inv.ipHash,
                    deviceId=inv.deviceId,
                    createdAt=inv.createdAt,
                )
                for inv in rows[:limit]
            ],
            total=len(rows),
        )
    )


@router.get("/admin/users", response_model=Envelope[UserPage], summary="用户列表（含行为聚合，做分析用）")
def users_page(
    admin: AdminDep,
    ctx: CtxDep,
    q: str | None = Query(default=None, description="按昵称或 uid 模糊查"),
    source: str | None = Query(default=None, description="sso / local / dev"),
    flagged: bool = Query(default=False, description="只看命中过风控的用户"),
    limit: int = Query(default=100, ge=1, le=500),
) -> Envelope[UserPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    keyword = (q or "").strip().lower()
    rows = []
    for account in store.accounts.values():
        if source and account.source != source:
            continue
        if flagged and not account.riskFlags:
            continue
        if keyword and keyword not in account.nickname.lower() and keyword not in account.accountId.lower():
            continue
        stats = store.user_stats(account.accountId)
        rows.append(
            UserRow(
                accountId=account.accountId,
                nickname=account.nickname,
                source=account.source,
                status=account.status,
                balance=account.balance,
                investedWorks=stats["investedWorks"],
                votesCast=stats["votesCast"],
                riskFlags=account.riskFlags,
                deviceId=account.deviceId,
                createdAt=account.createdAt,
                lastSeenAt=account.lastSeenAt,
            )
        )
    rows.sort(key=lambda row: (-row.votesCast, row.createdAt))
    return Envelope(data=UserPage(items=rows[:limit], total=len(rows)))


@router.get("/admin/events", response_model=Envelope[UserEventPage], summary="用户行为事件流（分析底座）")
def events_page(
    admin: AdminDep,
    ctx: CtxDep,
    uid: str | None = Query(default=None),
    event_type: str | None = Query(default=None, description="如 user.register / user.login / vote.invest"),
    limit: int = Query(default=100, ge=1, le=500),
) -> Envelope[UserEventPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = [
        event
        for event in store.user_events
        if (not uid or event.uid == uid) and (not event_type or event.type == event_type)
    ]
    return Envelope(
        data=UserEventPage(
            items=[
                UserEventRow(
                    uid=event.uid,
                    type=event.type,
                    payload=event.payload,
                    deviceId=event.deviceId,
                    requestId=event.requestId,
                    createdAt=event.createdAt,
                )
                for event in rows[:limit]
            ],
            total=len(rows),
        )
    )


@router.post(
    "/admin/investments/{investmentId}/exclude",
    response_model=Envelope[RiskRow],
    summary="剔除一条可疑投票（退回余额、移出榜单）",
)
def exclude_investment(
    investmentId: str, payload: ExcludeInvestmentRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[RiskRow]:
    """剔除而不是删除：票与钱原路退回，记录留痕，结算时不再计入。"""
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = next((row for row in store.investments if row.investmentId == investmentId), None)
    if record is None:
        raise not_found("投票记录不存在")
    if record.status != "excluded":
        record.status = "excluded"
        record.excludedReason = payload.reason or "命中风控规则，人工剔除"
        held = store.holding(record.accountId, record.workId)
        store.set_holding(record.accountId, record.workId, max(0, held - record.amount))
        account = store.accounts.get(record.accountId)
        if account is not None:
            account.balance += record.amount
        _audit(
            ctx,
            admin,
            action="investment.exclude",
            target=investmentId,
            detail=f"{record.accountId} @ {record.workId} 退役 {record.amount} 元：{record.excludedReason}",
        )
    return Envelope(
        data=RiskRow(
            investmentId=record.investmentId,
            accountId=record.accountId,
            workId=record.workId,
            amount=record.amount,
            status=record.status,
            flags=record.flags,
            ipHash=record.ipHash,
            deviceId=record.deviceId,
            createdAt=record.createdAt,
        )
    )
