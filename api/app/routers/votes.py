"""投票（注资）、钱包、改投。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.config import event_config
from app.deps import API_PREFIX, ERROR_RESPONSES, AccountDep, IdempotencyDep, require_event
from app.domain.rules import (
    InvestContext,
    ReallocateContext,
    assert_invest,
    assert_reallocate,
    assert_refund_keeps_diversification,
)
from app.domain.clock import iso, now
from app.errors import forbidden, invalid, not_found
from app.models import AuditRecord
from app.schemas import Envelope, InvestRequest, InvestResult, ReallocateRequest, Wallet
from app.security.context import CtxDep
from app.security.ratelimit import limiter
from app.security.risk import assess_invest
from app.store import store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["投票"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


def _as_int(value: float | None, message: str) -> int:
    if value is None or isinstance(value, bool):
        raise invalid(message)
    number = float(value)
    if not number.is_integer():
        raise invalid(message)
    return int(number)


def _wallet(account_id: str, balance: int, reallocations_used: int) -> Wallet:
    return Wallet(
        balance=balance,
        investedWorks=store.distinct_holdings(account_id),
        reallocationsUsed=reallocations_used,
        reallocationLimit=event_config.reallocation_limit,
        holdings=store.holdings_of(account_id),
    )


@router.post(
    "/works/{workId}/investments",
    response_model=Envelope[InvestResult],
    summary="注资（1 张 = 100 票，须 ≥8 字评语）",
)
def invest(
    workId: str,
    payload: InvestRequest,
    account: AccountDep,
    key: IdempotencyDep,
    ctx: CtxDep,
) -> Envelope[InvestResult]:
    record = store.works.get(workId)
    if record is None:
        raise not_found("作品不存在")

    limiter.hit("invest", account_id=account.accountId, ip_hash=ctx.ipHash)
    if account.status == "frozen":
        raise forbidden("账号因异常投票被暂停投票，请联系活动运营")

    # 幂等重放优先于业务校验：网络重试不该被「已投过」挡回去
    if key and key in store.idempotency:
        cached = store.idempotency[key]
        if isinstance(cached, InvestResult):
            return Envelope(data=cached)

    amount = _as_int(payload.amount, "票数必须是正整数")
    comment = payload.comment.strip()

    assert_invest(
        InvestContext(
            account=account,
            work=record,
            amount=amount,
            comment=comment,
            distinct_holdings=store.distinct_holdings(account.accountId),
            now=now(),
            once_per_work=event_config.once_per_work,
            already_invested=store.holding(account.accountId, workId) > 0,
        )
    )

    account.balance -= amount
    flags = assess_invest(
        account=account,
        work_id=workId,
        ip_hash=ctx.ipHash,
        device_id=ctx.deviceId,
        comment=comment,
        store=store,
    )
    investment = store.add_investment(
        account_id=account.accountId,
        work_id=workId,
        amount=amount,
        comment=comment,
        idempotency_key=key,
        ip_hash=ctx.ipHash,
        device_id=ctx.device,
        flags=flags,
    )
    if flags:
        # 只在命中信号时落审计，避免正常投票把审计表刷满
        store.add_audit(
            AuditRecord(
                auditId=str(uuid.uuid4()),
                action="invest.flagged",
                actorId=account.accountId,
                target=workId,
                outcome="ok",
                detail=", ".join(flags),
                ipHash=ctx.ipHash,
                deviceId=ctx.deviceId,
                userAgent=ctx.userAgent,
                requestId=ctx.requestId,
                createdAt=iso(now()),
            )
        )
        account.riskFlags = sorted(set(account.riskFlags) | set(flags))
    _ = investment
    store.add_event(
        account.accountId,
        "vote.invest",
        payload={"workId": workId, "amount": amount, "flags": flags},
        ctx=ctx,
    )

    result = InvestResult(
        balance=account.balance,
        investedWorks=store.distinct_holdings(account.accountId),
        diversified=store.distinct_holdings(account.accountId) >= 2,
        reallocationsUsed=account.reallocationsUsed,
    )
    if key:
        store.idempotency[key] = result
    return Envelope(data=result)


@router.get("/wallet", response_model=Envelope[Wallet], summary="活动钱包")
def wallet(account: AccountDep) -> Envelope[Wallet]:
    return Envelope(data=_wallet(account.accountId, account.balance, account.reallocationsUsed))


@router.post(
    "/portfolio/reallocate",
    response_model=Envelope[Wallet],
    summary="改投（上限 3 次，12/28 锁仓）",
)
def reallocate(
    payload: ReallocateRequest,
    account: AccountDep,
    key: IdempotencyDep,
    ctx: CtxDep,
) -> Envelope[Wallet]:
    limiter.hit("reallocate", account_id=account.accountId, ip_hash=ctx.ipHash)
    if account.status == "frozen":
        raise forbidden("账号因异常投票被暂停投票，请联系活动运营")
    if key and key in store.idempotency:
        cached = store.idempotency[key]
        if isinstance(cached, Wallet):
            return Envelope(data=cached)

    from_work_id = payload.fromWorkId.strip()
    to_work_id = payload.toWorkId.strip() if payload.toWorkId else None
    amount = _as_int(payload.amount, f"改投金额必须是 {event_config.note_value} 的整数倍")
    from_amount = store.holding(account.accountId, from_work_id)
    to_work = store.works.get(to_work_id) if to_work_id else None

    assert_reallocate(
        ReallocateContext(
            account=account,
            from_work_id=from_work_id,
            to_work_id=to_work_id,
            amount=amount,
            from_amount=from_amount,
            to_work=to_work,
            now=now(),
        )
    )
    # 只有「改回余额」才需要守住分批原则；改到另一件作品不动总持仓数
    if to_work_id is None:
        assert_refund_keeps_diversification(store.distinct_holdings(account.accountId))

    store.set_holding(account.accountId, from_work_id, from_amount - amount)
    if to_work_id:
        store.set_holding(
            account.accountId, to_work_id, store.holding(account.accountId, to_work_id) + amount
        )
    else:
        account.balance += amount
    account.reallocationsUsed += 1

    result = _wallet(account.accountId, account.balance, account.reallocationsUsed)
    if key:
        store.idempotency[key] = result
    return Envelope(data=result)
