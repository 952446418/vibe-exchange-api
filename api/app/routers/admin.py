"""运营后台：审核队列、作品过审、评语隐藏、活动开关、结算预览、审计与风控。

后台每个会改变对外状态的写操作都要留审计：谁、什么时候、从哪个 IP/设备、做了什么。
活动只有三天结算窗口，事后追不了就只能认，所以留痕放在写操作里，不靠日志兜底。
"""

from __future__ import annotations

import csv
import hmac
import io
import os
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Response

from app.config import phase_at, runtime_flags
from app.deps import API_PREFIX, ERROR_RESPONSES, AdminDep, require_event
from app.domain.clock import iso, now
from app.domain import linkcheck
from app.domain import window as window_domain
from app.domain.settlement import split_amount
from app.domain.snapshot import take_snapshot as take_snapshot_now
from app.errors import conflict, forbidden, invalid, not_found
from app.models import AuditRecord
from app.schemas import (
    AccountStatusRequest,
    AccountStatusResult,
    AdminLoginRequest,
    AdminSession,
    LinkCheckResult,
    AdminReviewQueue,
    AdminWorkPage,
    AuditPage,
    AuditRow,
    Envelope,
    EventConfigOut,
    EventPatchRequest,
    EventWindowOut,
    EventWindowPatch,
    ExcludeInvestmentRequest,
    ModerationRequest,
    ModerationResult,
    RankSnapshotMeta,
    RankSnapshotPage,
    RankSnapshotTaken,
    RiskPage,
    RiskRow,
    Settlement,
    UserEventPage,
    UserEventRow,
    UserPage,
    UserRow,
    WorkDecisionRequest,
    WorkDecisionResult,
    WorkStatusRequest,
    WorkStatusResult,
)
from app.security import tokens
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


def _actor_label(admin) -> str:
    """审计里的操作人：后台令牌是共用密钥，所以把登录时填的署名带上。

    形如 `admin/李梨`；没填署名就是 `admin`，游客操作是 `anonymous`。
    """
    account_id = getattr(admin, "accountId", None)
    if not account_id:
        return "anonymous"
    nickname = (getattr(admin, "nickname", None) or "").strip()
    if account_id == "admin" and nickname.startswith("admin/"):
        return nickname
    return account_id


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
            actorId=_actor_label(admin),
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


@router.post(
    "/admin/session",
    response_model=Envelope[AdminSession],
    summary="运营密钥换后台令牌（未配置 VIBE_ADMIN_SECRET 时关闭）",
)
def admin_session(payload: AdminLoginRequest, ctx: CtxDep) -> Envelope[AdminSession]:
    """给运营用的最小登录方式：一个服务端密钥换 12 小时后台令牌。

    为什么不复用活动账号：运营不该占用投资人额度，也不该因为一次误操作
    把自己变成榜单上的「投资人」。没配密钥时这里直接 403，不留默认口令。
    """
    secret = os.getenv("VIBE_ADMIN_SECRET", "").strip()
    if not secret:
        raise forbidden("未配置运营密钥，后台登录已关闭")
    # 按 IP 限速：密钥错误也走同一个额度，避免被当成口令爆破入口
    limiter.hit("auth", account_id="", ip_hash=ctx.ipHash)
    if not hmac.compare_digest(payload.secret, secret):
        raise invalid("运营密钥不正确", "BAD_ADMIN_SECRET")
    actor = (payload.name or "").strip()[:24] or None
    token, expires_at = tokens.issue("admin", admin=True, name=actor)
    _audit(
        ctx,
        admin=None,
        action="admin.login",
        detail="运营密钥登录" + (f" · 署名 {actor}" if actor else ""),
    )
    return Envelope(
        data=AdminSession(
            token=token,
            expiresAt=iso(datetime.fromtimestamp(expires_at, tz=timezone.utc)),
            accountId="admin",
            actor=actor,
        )
    )


@router.get("/admin/reviews", response_model=Envelope[AdminReviewQueue], summary="审核队列：挂牌 + 评语")
def review_queue(admin: AdminDep, ctx: CtxDep) -> Envelope[AdminReviewQueue]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    pending = [admin_work(work) for work in store.list_works(status="pending")]
    reviews = [
        review_row(row, store.work_map(), store.account_map())
        for row in store.list_reviews(limit=50)
    ]
    return Envelope(data=AdminReviewQueue(works=pending, reviews=reviews))


@router.post("/admin/works/{workId}/review", response_model=Envelope[WorkDecisionResult], summary="作品过审 / 驳回")
def decide_work(
    workId: str, payload: WorkDecisionRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[WorkDecisionResult]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = store.get_work(workId)
    if record is None:
        raise not_found("作品不存在")
    before = record.status
    status = "listed" if payload.approve else "rejected"
    reason = None if payload.approve else (payload.reason or "内容不合规")
    store.set_work_status(workId, status, reject_reason=reason)
    record = record.model_copy(update={"status": status, "rejectReason": reason})
    _audit(
        ctx,
        admin,
        action="work.decide",
        target=workId,
        detail=f"{before} -> {record.status}：{record.rejectReason or '通过'}",
    )
    return Envelope(data=WorkDecisionResult(workId=record.workId, status=record.status))


@router.get("/admin/works", response_model=Envelope[AdminWorkPage], summary="作品列表（可按状态筛，含驳回/停牌原因）")
def list_admin_works(
    admin: AdminDep,
    ctx: CtxDep,
    status: str | None = Query(default=None, pattern="^(pending|listed|rejected|halted)$"),
    limit: int = Query(default=200, ge=1, le=500),
) -> Envelope[AdminWorkPage]:
    """公开接口只给 listed，停牌和驳回的作品运营得能自己看见，否则没法恢复。"""
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = store.list_works(status=status)
    rows.sort(key=lambda work: work.number)
    return Envelope(
        data=AdminWorkPage(items=[admin_work(work) for work in rows[:limit]], total=len(rows))
    )


@router.post("/admin/works/{workId}/status", response_model=Envelope[WorkStatusResult], summary="作品停牌 / 恢复上架")
def set_work_status(
    workId: str, payload: WorkStatusRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[WorkStatusResult]:
    """停牌 = 停止注资、退出榜单与结算，票不退（恢复后回榜）。

    版权/内容事故时不能等下架复核完再处理，这里给运营一个立刻止血的开关；
    票不退是有意的：否则停牌会被用来当“清票”按钮。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = store.get_work(workId)
    if record is None:
        raise not_found("作品不存在")
    before = record.status
    if before == "pending":
        raise conflict("作品还没过审，先走审核", "WORK_PENDING_REVIEW")
    reason = None if payload.status == "listed" else (payload.reason or "运营停牌复核")
    store.set_work_status(
        workId, payload.status, halted_reason=reason if payload.status == "halted" else None
    )
    record = record.model_copy(
        update={"status": payload.status, "haltedReason": reason if payload.status == "halted" else None}
    )
    _audit(
        ctx,
        admin,
        action="work.status",
        target=workId,
        detail=f"{before} -> {payload.status}：{reason or '恢复上架'}",
    )
    return Envelope(
        data=WorkStatusResult(
            workId=record.workId, status=record.status, haltedReason=record.haltedReason
        )
    )


@router.post("/admin/users/{accountId}/status", response_model=Envelope[AccountStatusResult], summary="冻结 / 解冻账号")
def set_account_status(
    accountId: str, payload: AccountStatusRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[AccountStatusResult]:
    """冻结后该账号不能再投票、写评语、投稿；已投的票保留（是否剔除走单条剔除）。

    刷票通常是一台设备开一堆号：只剔除单条清不干净，必须有按号封停这一手。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    if accountId == "admin":
        raise forbidden("运营账号不能被冻结")
    account = store.get_account(accountId)
    if account is None:
        raise not_found("账号不存在")
    store.set_user_status(accountId, payload.status)
    _audit(
        ctx,
        admin,
        action="user.status",
        target=accountId,
        detail=f"active -> {payload.status}：{payload.reason or '手动调整'}",
    )
    return Envelope(
        data=AccountStatusResult(
            accountId=accountId, status=payload.status, balance=account.balance
        )
    )


@router.post("/admin/reviews/{reviewId}", response_model=Envelope[ModerationResult], summary="评语隐藏 / 恢复")
def moderate_review(
    reviewId: str, payload: ModerationRequest, admin: AdminDep, ctx: CtxDep
) -> Envelope[ModerationResult]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    stored = store.get_review(reviewId)
    if stored is None:
        raise not_found("评语不存在")
    record = (
        store.set_review_status(
            reviewId, "published" if payload.action == "restore" else "hidden"
        )
        or stored
    )
    _audit(ctx, admin, action=f"review.{payload.action}", target=reviewId, detail=record.comment[:40])
    return Envelope(data=ModerationResult(reviewId=record.reviewId, status=record.status))


def _config_out() -> EventConfigOut:
    return EventConfigOut(
        tradingEnabled=runtime_flags.trading_enabled,
        awardsPublished=runtime_flags.awards_published,
        headline=runtime_flags.headline,
        pickOfTheDay=runtime_flags.pick_of_the_day,
        phase=phase_at(now()),
    )


@router.get("/admin/event", response_model=Envelope[EventConfigOut], summary="读当前活动配置（开关盘 / 放榜 / 播报文案）")
def read_event(admin: AdminDep, ctx: CtxDep) -> Envelope[EventConfigOut]:
    """后台「活动开关」页签进入时先读一次，避免只靠 PATCH 返回值猜当前状态。"""
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    return Envelope(data=_config_out())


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
    return Envelope(data=_config_out())


def _window_out(window: dict[str, datetime]) -> EventWindowOut:
    return EventWindowOut(
        opensAt=window["opensAt"].isoformat(),
        reallocateUntil=window["reallocateUntil"].isoformat(),
        closeAt=window["closeAt"].isoformat(),
        awardsAt=window["awardsAt"].isoformat(),
        phase=phase_at(now()),
        overridden=window_domain.overridden(),
        defaults={name: value.isoformat() for name, value in window_domain.defaults().items()},
    )


@router.get("/admin/window", response_model=Envelope[EventWindowOut], summary="活动时间窗（含后台覆盖）")
def read_window(admin: AdminDep, ctx: CtxDep) -> Envelope[EventWindowOut]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    return Envelope(data=_window_out(window_domain.current()))


@router.patch("/admin/window", response_model=Envelope[EventWindowOut], summary="改活动时间窗（改完立即生效，不用重启）")
def patch_window(
    payload: EventWindowPatch, admin: AdminDep, ctx: CtxDep
) -> Envelope[EventWindowOut]:
    """运营最常做的一次性调整：提前开盘、故障推迟、改锁仓时间。

    以前写死在 env 里，改一次要重启容器——开盘当天不适合重启，所以改成写库覆盖：
    进程内 10 秒缓存，多 worker 最多 10 秒全部对齐。
    `reset=true` 一键回落到 env 默认，避免慌的时候记不住原值。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    if payload.reset:
        window = window_domain.reset()
        _audit(ctx, admin, action="event.window", detail="全部时间点回落到 env 默认")
        return Envelope(data=_window_out(window))

    changes: dict[str, str | None] = {}
    for name in ("opensAt", "reallocateUntil", "closeAt", "awardsAt"):
        if name in payload.model_fields_set:
            value = getattr(payload, name)
            changes[name] = None if value is None else value.isoformat()
    if not changes:
        raise invalid("没有要改的时间点", "EMPTY_WINDOW_PATCH")

    before = window_domain.current()
    try:
        window = window_domain.apply(changes)
    except ValueError as exc:
        raise invalid(str(exc), "BAD_WINDOW_ORDER") from exc

    detail = "; ".join(
        f"{name} {before[name].strftime('%m-%d %H:%M')}→{window[name].strftime('%m-%d %H:%M')}"
        for name in changes
        if before[name] != window[name]
    ) or "提交与现值一致"
    _audit(ctx, admin, action="event.window", detail=detail)
    return Envelope(data=_window_out(window))


@router.get("/admin/settlement", response_model=Envelope[Settlement], summary="结算预览（只出比例，不出金额）")
def preview_settlement(admin: AdminDep, ctx: CtxDep) -> Envelope[Settlement]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    return Envelope(data=current_settlement())


@router.get(
    "/admin/settlement/export",
    summary="结算名单导出（CSV，奖金列按总池换算）",
    response_class=Response,
)
def export_settlement(
    admin: AdminDep,
    ctx: CtxDep,
    totalPool: float | None = Query(
        default=None, ge=0, description="奖金总额（元）；不传则金额列留空，只出比例"
    ),
) -> Response:
    """导出发奖名单。

    为什么是 CSV 而不是 xlsx：这一步只是把名单交给财务/运营，CSV 用 Excel 双击就能开，
    不需要为了一个导出把 openpyxl 塞进镜像。金额列在奖金总额未定时留空，
    定下来之后带 `?totalPool=100000` 重导一次即可，比例口径不变。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    settlement = current_settlement()
    works = store.work_map()
    accounts = store.account_map()

    def _amount(share: float) -> str:
        return "" if totalPool is None else f"{split_amount(share, totalPool):.2f}"

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "类型",
            "名次",
            "作品编号",
            "作品名",
            "获奖人/投资人",
            "uid",
            "占总奖金池",
            "金额(元)",
        ]
    )
    for award in settlement.creators:
        work = works.get(award.workId)
        creator = accounts.get(work.authorId) if work else None
        writer.writerow(
            [
                "创作者",
                award.rank,
                work.number if work else "",
                work.title if work else "",
                creator.nickname if creator else (work.author if work else ""),
                work.authorId if work else "",
                f"{award.share:.0%}",
                _amount(award.share),
            ]
        )
    for rank, award in enumerate(
        sorted(settlement.investors, key=lambda row: -row.share), start=1
    ):
        account = accounts.get(award.accountId)
        hits = "; ".join(
            f"{works[hit.workId].number if hit.workId in works else hit.workId}"
            f"×{hit.amount}"
            for hit in award.hits
        )
        writer.writerow(
            [
                "投资人",
                rank,
                "",
                hits,
                account.nickname if account else "",
                award.accountId,
                f"{award.share:.0%}",
                _amount(award.share),
            ]
        )
    # 汇总行方便财务核对总和是不是 100%。
    # 金额按「实际写出去的行」累加，而不是直接抄总池：一个奖项都没发出去时，合计必须是 0.00，
    # 否则财务会以为要打出去一整池钱。
    awarded = settlement.creatorTotal + settlement.investorTotal
    writer.writerow(
        [
            "合计",
            "",
            "",
            "",
            "",
            "",
            f"{awarded:.0%}",
            "" if totalPool is None else f"{split_amount(awarded, totalPool):.2f}",
        ]
    )

    _audit(
        ctx,
        admin,
        action="settlement.export",
        detail=f"创作者 {len(settlement.creators)} 行 / 投资人 {len(settlement.investors)} 行"
        + (f" / 总池 {totalPool} 元" if totalPool is not None else " / 只出比例"),
    )
    filename = f"vibe-2026-settlement-{iso(now())[:10]}.csv"
    # BOM 是为了 Excel 直接认出 UTF-8，不然中文全变问号
    body = "\ufeff" + buffer.getvalue()
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/admin/works/{workId}/link-check",
    response_model=Envelope[LinkCheckResult],
    summary="演示地址可达性探测（审核辅助，防 SSRF）",
)
def check_work_link(admin: AdminDep, ctx: CtxDep, workId: str) -> Envelope[LinkCheckResult]:
    """审核时点一下，判断投稿填的演示地址是不是真能打开。

    只做只读探测，不因为打不开就自动驳回——有些站点会拦机房 IP，
    最终还是要人看一眼。探测本身记审计，出问题能回溯是谁探了哪个地址。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    record = store.get_work(workId)
    if record is None:
        raise not_found("作品不存在")
    result = linkcheck.check(record.demoUrl)
    _audit(
        ctx,
        admin,
        action="work.linkcheck",
        target=workId,
        detail=f"{record.demoUrl} → {'可达' if result['ok'] else '不可达'} {result.get('status') or result.get('error')}",
    )
    return Envelope(data=LinkCheckResult(**result))


@router.get(
    "/admin/snapshots",
    response_model=Envelope[RankSnapshotPage],
    summary="每日 12:00 榜单快照（索引）",
)
def list_snapshots(
    admin: AdminDep,
    ctx: CtxDep,
    limit: int = Query(default=30, ge=1, le=90),
) -> Envelope[RankSnapshotPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = store.list_rank_snapshots(limit=limit)
    return Envelope(
        data=RankSnapshotPage(
            items=[
                RankSnapshotMeta(
                    day=row["day"], takenAt=row["takenAt"], phase=row["phase"]
                )
                for row in rows
            ],
            total=len(rows),
        )
    )


@router.post(
    "/admin/snapshots",
    response_model=Envelope[RankSnapshotTaken],
    summary="手动打一张榜单快照（演练/补打用）",
)
def take_snapshot(
    admin: AdminDep,
    ctx: CtxDep,
    day: str | None = Query(default=None, description="补打某天，格式 2026-12-28；不传则按今天"),
) -> Envelope[RankSnapshotTaken]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    if phase_at(now()) == "before_open":
        # 开盘前没有任何投票，打出来的快照全是空壳，补打也没意义；等开盘后再补漏的那天
        raise conflict("活动尚未开盘，没有可快照的榜单")
    payload = take_snapshot_now(day=day)
    _audit(
        ctx,
        admin,
        action="snapshot.take",
        target=payload.get("day"),
        detail=f"phase={payload.get('phase')} 作品={payload.get('listed')} 参与人={payload.get('participants')}",
    )
    return Envelope(
        data=RankSnapshotTaken(
            day=payload["day"],
            takenAt=payload["takenAt"],
            phase=payload["phase"],
            listed=payload.get("listed", 0),
            participants=payload.get("participants", 0),
            works=len(payload.get("works", [])),
        )
    )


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
            total=store.count_audit(),
        )
    )


@router.get("/admin/audit/export", summary="导出审计流水（CSV，带操作人署名）")
def export_audit(
    admin: AdminDep,
    ctx: CtxDep,
    limit: int = Query(default=2000, ge=1, le=20000, description="最多导出多少条"),
    action: str | None = Query(default=None, description="按动作过滤，如 work.decide"),
) -> Response:
    """审计导出给合规/事后复盘：谁、什么时候、哪个 IP/设备、干了什么。

    IP/设备在库里只有哈希，导出后也拿不到真实 IP。
    """
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = store.audit_page(limit=limit, action=action)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["时间", "动作", "操作人", "对象", "结果", "说明", "IP哈希", "设备", "请求ID"])
    for row in rows:
        writer.writerow(
            [
                row.createdAt,
                row.action,
                row.actorId or "",
                row.target or "",
                "通过" if row.outcome == "ok" else "拒绝",
                row.detail or "",
                row.ipHash or "",
                row.deviceId or "",
                row.requestId or "",
            ]
        )
    _audit(
        ctx,
        admin,
        action="audit.export",
        detail=f"导出 {len(rows)} 条" + (f" / 动作 {action}" if action else ""),
    )
    filename = f"vibe-2026-audit-{iso(now())[:10]}.csv"
    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/admin/risk", response_model=Envelope[RiskPage], summary="可疑投票（命中风控信号）")
def risk_page(
    admin: AdminDep,
    ctx: CtxDep,
    limit: int = Query(default=100, ge=1, le=500),
) -> Envelope[RiskPage]:
    limiter.hit("admin", account_id=admin.accountId, ip_hash=ctx.ipHash)
    rows = [inv for inv in store.list_investments() if inv.flags]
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
    for account in store.list_accounts():
        if account.accountId == "admin":
            # 运营账号不是活动用户，别让它出现在数据分析和人群圈选里
            continue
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
    rows = store.list_user_events(uid=uid, event_type=event_type, limit=limit)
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
    record = store.get_investment(investmentId)
    if record is None:
        raise not_found("投票记录不存在")
    if record.status != "excluded":
        reason = payload.reason or "命中风控规则，人工剔除"
        excluded = store.exclude_investment(investmentId, reason)
        if excluded is not None:
            record = excluded[0]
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
