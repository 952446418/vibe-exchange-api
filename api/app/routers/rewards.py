"""发钞、收盘公示、投资人战绩。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import event_config, runtime_flags
from app.deps import API_PREFIX, ERROR_RESPONSES, AccountDep, require_event
from app.domain.rules import ensure_trading
from app.errors import conflict
from app.schemas import AwardItem, AwardWork, Awards, Envelope, InvestorReport, ShareClaimResult
from app.services import current_settlement
from app.store import store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["发钞"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


@router.post("/share/claims", response_model=Envelope[ShareClaimResult], summary="领取今日分享奖励（每日最多 +3 张）")
def claim_share(account: AccountDep) -> Envelope[ShareClaimResult]:
    """原契约缺发钞入口，这是本仓库补的接口。

    上线前要接官网 share_events：校验「好友有效点击」再发，并把 share_event_id 落库去重。
    现在只按「每人每自然日 3 次」封顶，防自己刷。
    """
    ensure_trading()

    used = store.share_claims_today(account.accountId)
    if used >= event_config.share_daily_bonus_limit:
        raise conflict(
            f"今天分享奖励已领满 {event_config.share_daily_bonus_limit} 张", "SHARE_LIMIT"
        )

    store.add_share_claim(account_id=account.accountId, notes=1)
    account.balance += event_config.note_value
    return Envelope(
        data=ShareClaimResult(
            granted=1,
            todayGranted=used + 1,
            dailyLimit=event_config.share_daily_bonus_limit,
            balance=account.balance,
        )
    )


@router.get("/awards", response_model=Envelope[Awards], summary="收盘公示（published 才展示）")
def get_awards() -> Envelope[Awards]:
    if not runtime_flags.awards_published:
        return Envelope(data=Awards(published=False, items=[]))

    settlement = current_settlement()
    items: list[AwardItem] = []

    for row in settlement.creators:
        work = store.works.get(row.workId)
        items.append(
            AwardItem(
                prize=f"创作奖 Top{row.rank}",
                nickname=work.author if work else "",
                work=(
                    AwardWork(workId=work.workId, title=work.title, number=work.number)
                    if work
                    else None
                ),
                detail=f"占创作者奖金池 {row.share:.0%} · 作品编号 {work.number if work else '-'}",
            )
        )

    for row in settlement.investors:
        account = store.accounts.get(row.accountId)
        items.append(
            AwardItem(
                prize="慧眼投资人",
                nickname=account.nickname if account else row.accountId,
                work=None,
                detail=f"占投资人奖金池 {row.share:.0%} · 命中 {len(row.hits)} 件作品",
            )
        )

    return Envelope(data=Awards(published=True, items=items))


@router.get("/investor-report", response_model=Envelope[InvestorReport], summary="投资人的邀请码与战绩")
def investor_report(account: AccountDep) -> Envelope[InvestorReport]:
    code = f"LG-{account.accountId[-6:].upper()}"
    return Envelope(
        data=InvestorReport(
            investedWorks=store.distinct_holdings(account.accountId),
            inviteCode=code,
            link=f"https://linkgen.cc/vibe/?ref={code[3:]}&act={event_config.event_id}",
        )
    )
