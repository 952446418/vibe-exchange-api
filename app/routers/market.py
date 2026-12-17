"""大盘、快讯流、榜单。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.config import phase_at, rankings_hidden_at, runtime_flags
from app.deps import API_PREFIX, require_event
from app.domain.clock import iso, now
from app.schemas import (
    Envelope,
    Feed,
    FeedItem,
    InvestorRow,
    Market,
    RankedRow,
    Rankings,
)
from app.store import categories, review_row, store

router = APIRouter(prefix=API_PREFIX, tags=["行情"], dependencies=[Depends(require_event)])

BoardName = Annotated[str, Query(description="榜单类型：main / investors / reviews / fun")]


@router.get("/market", response_model=Envelope[Market], summary="大盘")
def get_market() -> Envelope[Market]:
    current = now()
    listed = sum(1 for work in store.works.values() if work.status == "listed")
    return Envelope(
        data=Market(
            listed=listed,
            headline=runtime_flags.headline,
            asOf=iso(current),
            categories=categories,
            phase=phase_at(current),
        )
    )


@router.get("/feed", response_model=Envelope[Feed], summary="近期注资 · 最新 50 条")
def get_feed() -> Envelope[Feed]:
    items = [
        FeedItem(
            workId=row.workId,
            title=row.title,
            number=row.number,
            nickname=row.nickname,
            avatarUrl=row.avatarUrl,
            createdAt=row.createdAt,
        )
        for row in store.feed[:50]
    ]
    return Envelope(data=Feed(items=items))


@router.get("/rankings", response_model=Envelope[Rankings], summary="榜单（12/28–12/30 隐藏排名）")
def get_rankings(board: BoardName = "main") -> Envelope[Rankings]:
    current = now()
    hidden = rankings_hidden_at(current)

    if hidden:
        # 锁仓期只回数量，不回顺序与票数，避免最后三天被带节奏
        return Envelope(
            data=Rankings(asOf=iso(current), hidden=True, board=board, items=[], investors=[], reviews=[])
        )

    works = [
        (work, store.votes_for(work.workId))
        for work in store.works.values()
        if work.status == "listed"
    ]
    ranked = sorted(
        ((work, votes) for work, votes in works if votes > 0),
        key=lambda pair: (-pair[1], pair[0].workId),
    )[:20]
    items = [
        RankedRow(
            rank=index + 1,
            workId=work.workId,
            number=work.number,
            title=work.title,
            category=work.category,
            author=work.author,
            votes=None,  # 公开页不显示票数与金额
        )
        for index, (work, _votes) in enumerate(ranked)
    ]

    reviews = [
        review_row(row, store.works, store.accounts)
        for row in store.reviews
        if row.status == "published"
    ][:10]

    investors = [
        InvestorRow(
            rank=0,
            accountId=account.accountId,
            nickname=account.nickname,
            investedWorks=store.distinct_holdings(account.accountId),
            balance=None,
        )
        for account in store.accounts.values()
    ]
    investors = [row for row in investors if row.investedWorks > 0]
    investors.sort(key=lambda row: -row.investedWorks)
    investors = [
        row.model_copy(update={"rank": index + 1}) for index, row in enumerate(investors[:20])
    ]

    return Envelope(
        data=Rankings(
            asOf=iso(current),
            hidden=False,
            board=board,
            items=items,
            investors=investors,
            reviews=reviews,
        )
    )
