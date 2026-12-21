"""观猹（TokenDance）后台：全体用户的 token 视图、码池、批量刷新。

**能力边界写在最前面**（页面也要照抄）：官方没有平台级汇总接口，一把 Key 只能查
它所属的那个人。所以这里看到的是「我们遍历已绑定用户的 Key 聚合出来的镜像」：
- 未绑定的用户没有数据，不是 0；
- 数值不是实时，页面上必须标 `refreshedAt`；
- 刷新受「同一用户 1 秒 1 次」限流约束，批量只能串行且有上限。
"""

from __future__ import annotations

import csv
import io
import uuid

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from app.deps import API_PREFIX, ERROR_RESPONSES, AdminDep, require_event
from app.domain import tokendance as td
from app.domain.clock import iso, now
from app.models import AuditRecord
from app.routers.admin import _collect_users
from app.routers.tokendance import (
    USAGE_WINDOW,
    _aggregate,
    _audit as _td_audit,
    _has_track_work,
    _plain_key,
    _track_urls,
    _usage_window,
)
from app.schemas import (
    Envelope,
    TokendanceClaimBatchIn,
    TokendanceClaimBatchResult,
    TokendanceCodePage,
    TokendanceCodeRow,
    TokendanceImportIn,
    TokendanceImportResult,
    TokendanceRefreshIn,
    TokendanceRefreshResult,
    TokendanceUserPage,
    TokendanceUserRow,
)
from app.security import secretbox
from app.store import store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["观猹·后台"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)

USAGE_NOTE = (
    "数据来源：TokenDance 开放平台（余额 / 用量接口），用每位用户授权的 Key 逐个拉取后"
    "按 App URL 聚合。官方没有平台级汇总接口，所以：未绑定的用户没有数据（不是 0），"
    "数值为快照（见刷新时间），不是实时值。"
)


def _audit(action: str, actor: str, target: str, detail: str = "") -> None:
    store.add_audit(
        AuditRecord(
            auditId=uuid.uuid4().hex,
            action=action,
            actorId=actor,
            target=target,
            detail=detail[:500] or None,
            createdAt=iso(now()),
        )
    )


def _refresh_one(account_id: str) -> bool:
    """拉一次余额 + 近 7 天用量。返回是否真的刷了（未绑定/已失效返回 False）。"""
    record = store.tokendance_key(account_id)
    if record is None or record.status != "active":
        return False
    try:
        key = secretbox.decrypt(record.keyEnc)
    except ValueError:
        return False
    stamp = iso(now())
    snapshot = td.balance(key)
    store.touch_tokendance_balance(
        account_id,
        balance=snapshot["balance"],
        credits=snapshot["credits"],
        credits_used=snapshot["creditsUsed"],
        checked_at=stamp,
    )
    rows = td.usage(key, limit=500, window=_usage_window())
    calls, cost, models, app_urls, last = _aggregate(rows, _track_urls())
    store.put_tokendance_usage(
        _usage_record(account_id, calls, cost, models, app_urls, last, stamp)
    )
    return True


def _usage_record(account_id, calls, cost, models, app_urls, last, stamp):
    from app.models import TokendanceUsageRecord

    return TokendanceUsageRecord(
        accountId=account_id,
        windowKey=USAGE_WINDOW,
        calls=calls,
        cost=cost,
        models=models,
        appUrls=app_urls,
        lastCallAt=last,
        refreshedAt=stamp,
    )


@router.get(
    "/admin/tokendance/users",
    response_model=Envelope[TokendanceUserPage],
    summary="全体用户观猹视图（绑定 / 余额 / 近 7 天调用与消耗）",
)
def users(
    admin: AdminDep,
    only: str = Query(default="all", pattern="^(all|bound|invalid|unbound|track)$"),
    limit: int = Query(default=200, ge=1, le=500),
) -> Envelope[TokendanceUserPage]:
    accounts = _collect_users(None, None, False, None)
    works = store.list_works()
    track_authors = {work.authorId for work in works if work.tokendanceTrack}
    keys = {record.accountId: record for record in store.list_tokendance_keys(limit=1000)}

    items: list[TokendanceUserRow] = []
    latest: str | None = None
    for account in accounts:
        record = keys.get(account.accountId)
        usage = store.tokendance_usage(account.accountId, USAGE_WINDOW)
        has_track = account.accountId in track_authors
        if only == "bound" and record is None:
            continue
        if only == "unbound" and record is not None:
            continue
        if only == "invalid" and (record is None or record.status != "invalid"):
            continue
        if only == "track" and not has_track:
            continue
        if usage is not None and (latest is None or usage.refreshedAt > latest):
            latest = usage.refreshedAt
        email = store.credentials(account.accountId).get("email")
        items.append(
            TokendanceUserRow(
                accountId=account.accountId,
                nickname=account.nickname,
                email=str(email) if email else None,
                bound=record is not None,
                userId=None if record is None else record.userId,
                keyStatus=None if record is None else record.status,
                balance=(
                    None
                    if record is None or record.balance is None
                    else round(record.balance / td.MICRO_PER_YUAN, 2)
                ),
                calls7d=0 if usage is None else usage.calls,
                cost7d=0.0 if usage is None else round(usage.cost / td.MICRO_PER_YUAN, 2),
                appUrls=(
                    []
                    if usage is None
                    else [
                        {
                            "appUrl": url,
                            "calls": data.get("calls", 0),
                            "tokens": data.get("tokens", 0),
                            "isTrack": bool(data.get("isTrack", False)),
                        }
                        for url, data in sorted(
                            usage.appUrls.items(),
                            key=lambda kv: kv[1].get("tokens", 0),
                            reverse=True,
                        )
                    ]
                ),
                lastCallAt=None if usage is None else usage.lastCallAt,
                checkedAt=None if record is None else record.checkedAt,
                hasTrackWork=has_track,
            )
        )
    items.sort(key=lambda row: (row.cost7d, row.calls7d), reverse=True)
    return Envelope(
        data=TokendanceUserPage(
            items=items[:limit],
            total=len(items),
            refreshedAt=latest,
            usageNote=USAGE_NOTE,
        )
    )


@router.post(
    "/admin/tokendance/refresh",
    response_model=Envelope[TokendanceRefreshResult],
    summary="刷新用量快照（单个或批量，串行，受官方 1 次/秒 限流）",
)
def refresh(admin: AdminDep, payload: TokendanceRefreshIn) -> Envelope[TokendanceRefreshResult]:
    if payload.accountId:
        targets = [payload.accountId]
    else:
        targets = [record.accountId for record in store.list_tokendance_keys(limit=payload.limit)]
    refreshed = failed = 0
    for account_id in targets:
        try:
            if _refresh_one(account_id):
                refreshed += 1
        except (td.TokendanceError, ValueError):
            failed += 1
    stamp = iso(now())
    _audit(
        "tokendance.refresh",
        admin.accountId,
        payload.accountId or f"batch:{len(targets)}",
        f"刷新 {refreshed} 个，失败 {failed} 个",
    )
    return Envelope(
        data=TokendanceRefreshResult(
            refreshed=refreshed,
            failed=failed,
            skipped=len(targets) - refreshed - failed,
            refreshedAt=stamp,
        )
    )


def _claim_one(account_id: str, actor: str) -> str:
    """批量代兑单个账号：逐条复制 claim() 的核心流程，失败只记审计不抛给调用方。

    返回 claimed / failed / skipped / noCode 之一，由调用方计数。
    """
    if not _has_track_work(account_id):
        _audit("tokendance.claim.batch", actor, account_id, "skipped:no_track_work")
        return "skipped"
    if store.code_of_account(account_id) is not None:
        # redeemed / claimed / pending 一律不重复领
        _audit("tokendance.claim.batch", actor, account_id, "skipped:already_claimed_or_pending")
        return "skipped"

    key, _ = _plain_key(account_id)
    code = store.claim_redemption_code(account_id)
    if code is None:
        _audit("tokendance.claim.batch", actor, account_id, "no_code")
        return "noCode"

    try:
        credits = td.redeem(key, code.code)
    except td.TokendanceError as exc:
        # 与 claim() 一致：bad_request 标 invalid，网络/5xx 标 pending 绝不重试
        status = "invalid" if exc.kind == "bad_request" else "pending"
        note = exc.message if exc.kind == "bad_request" else f"{exc.kind}: {exc.message}"
        store.mark_redemption_code(code.code, status, note=note)
        _audit("tokendance.claim.batch", actor, account_id, f"failed:{status}")
        return "failed"
    if credits <= 0:
        store.mark_redemption_code(code.code, "pending", note="返回 credits=0")
        _audit("tokendance.claim.batch", actor, account_id, "failed:pending:credits=0")
        return "failed"

    store.mark_redemption_code(code.code, "redeemed", credits=credits)
    _td_audit(
        "tokendance.claim",
        account_id,
        secretbox.mask(key),
        f"代兑成功 {credits} 微元（{code.code[:4]}…{code.code[-4:]}）",
    )

    try:
        snapshot = td.balance(key)
        store.touch_tokendance_balance(
            account_id,
            balance=snapshot["balance"],
            credits=snapshot["credits"],
            credits_used=snapshot["creditsUsed"],
            checked_at=iso(now()),
        )
    except td.TokendanceError:
        pass
    _audit("tokendance.claim.batch", actor, account_id, f"claimed:{credits}")
    return "claimed"


@router.post(
    "/admin/tokendance/claim/batch",
    response_model=Envelope[TokendanceClaimBatchResult],
    summary="批量代兑 ¥58（用用户自己的 Key，串行）",
)
def claim_batch(admin: AdminDep, payload: TokendanceClaimBatchIn) -> Envelope[TokendanceClaimBatchResult]:
    if payload.accountId:
        targets = [payload.accountId]
    else:
        targets = [
            record.accountId
            for record in store.list_tokendance_keys(limit=payload.limit)
            if record.status == "active"
        ]

    counts = {"claimed": 0, "failed": 0, "skipped": 0, "noCode": 0}
    for account_id in targets:
        try:
            outcome = _claim_one(account_id, admin.accountId)
        except Exception as exc:  # 单个账号炸了不能中断后续账号
            _audit(
                "tokendance.claim.batch",
                admin.accountId,
                account_id,
                f"failed:{type(exc).__name__}",
            )
            counts["failed"] += 1
            continue
        counts[outcome] += 1

    _audit(
        "tokendance.claim.batch",
        admin.accountId,
        payload.accountId or f"batch:{len(targets)}",
        f"成功 {counts['claimed']}，失败 {counts['failed']}，跳过 {counts['skipped']}，无码 {counts['noCode']}",
    )
    return Envelope(
        data=TokendanceClaimBatchResult(
            claimed=counts["claimed"],
            failed=counts["failed"],
            skipped=counts["skipped"],
            noCode=counts["noCode"],
            finishedAt=iso(now()),
        )
    )


@router.get(
    "/admin/tokendance/codes",
    response_model=Envelope[TokendanceCodePage],
    summary="兑换码池：余量与发放记录",
)
def codes(
    admin: AdminDep,
    status: str | None = Query(default=None, pattern="^(unused|claimed|redeemed|invalid|pending)$"),
    limit: int = Query(default=200, ge=1, le=1000),
) -> Envelope[TokendanceCodePage]:
    rows = store.list_redemption_codes(status=status, limit=limit)
    return Envelope(
        data=TokendanceCodePage(
            stats=store.redemption_stats(),
            items=[
                TokendanceCodeRow(
                    code=row.code,
                    faceValue=row.faceValue,
                    batch=row.batch,
                    status=row.status,
                    accountId=row.accountId,
                    credits=(
                        None if row.credits is None else round(row.credits / td.MICRO_PER_YUAN, 2)
                    ),
                    note=row.note,
                    createdAt=row.createdAt,
                    claimedAt=row.claimedAt,
                    redeemedAt=row.redeemedAt,
                )
                for row in rows
            ],
        )
    )


def _parse_codes(text: str, batch: str, face_value: int) -> tuple[list[tuple[str, int, str]], int]:
    rows: list[tuple[str, int, str]] = []
    bad = 0
    for line in text.splitlines():
        cells = [cell.strip() for cell in line.replace("，", ",").split(",")]
        code = cells[0] if cells else ""
        if not code or code.startswith("#"):
            continue
        if len(code) < 6 or len(code) > 120:
            bad += 1
            continue
        value = face_value
        if len(cells) > 1 and cells[1]:
            try:
                value = int(cells[1])
            except ValueError:
                bad += 1
                continue
        row_batch = cells[2] if len(cells) > 2 and cells[2] else batch
        rows.append((code, max(1, min(value, 100_000)), row_batch[:64]))
    return rows, bad


@router.post(
    "/admin/tokendance/codes/import",
    response_model=Envelope[TokendanceImportResult],
    summary="批量导入兑换码（一行一枚，支持 码,面额,批次）",
)
def import_codes(admin: AdminDep, payload: TokendanceImportIn) -> Envelope[TokendanceImportResult]:
    rows, bad = _parse_codes(payload.text, payload.batch, payload.faceValue)
    result = store.import_redemption_codes(rows)
    _audit(
        "tokendance.codes.import",
        admin.accountId,
        payload.batch,
        f"新增 {result['added']}，重复 {result['duplicate']}，格式错 {bad}",
    )
    return Envelope(
        data=TokendanceImportResult(
            added=result["added"],
            duplicate=result["duplicate"],
            received=result["received"],
            stats=store.redemption_stats(),
        )
    )


@router.get("/admin/tokendance/codes.csv", summary="导出兑换码发放记录（CSV，含 BOM）")
def export_codes(admin: AdminDep) -> StreamingResponse:
    rows = store.list_redemption_codes(limit=5000)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["兑换码", "面额(元)", "批次", "状态", "领取账号", "到账(元)", "备注", "入库时间", "领取时间", "到账时间"])
    for row in rows:
        writer.writerow(
            [
                _cell(row.code),
                row.faceValue,
                _cell(row.batch),
                row.status,
                _cell(row.accountId or ""),
                "" if row.credits is None else round(row.credits / td.MICRO_PER_YUAN, 2),
                _cell(row.note or ""),
                row.createdAt,
                row.claimedAt or "",
                row.redeemedAt or "",
            ]
        )
    _audit("tokendance.codes.export", admin.accountId, "-", f"导出 {len(rows)} 行")
    data = "\ufeff" + buffer.getvalue()
    return StreamingResponse(
        iter([data.encode("utf-8")]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="tokendance-codes.csv"'},
    )


def _cell(value: str) -> str:
    """防 CSV 公式注入：`= + - @` 开头加单引号（导出层单独扫一遍）。"""
    text = str(value)
    if text[:1] in {"=", "+", "-", "@"}:
        return "'" + text
    return text
