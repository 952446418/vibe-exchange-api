"""运营后台：审核队列、作品过审、评语隐藏、活动开关、结算预览。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.config import phase_at, runtime_flags
from app.deps import API_PREFIX, ERROR_RESPONSES, AdminDep, require_event
from app.domain.clock import now
from app.errors import not_found
from app.schemas import (
    AdminReviewQueue,
    Envelope,
    EventConfigOut,
    EventPatchRequest,
    ModerationRequest,
    ModerationResult,
    Settlement,
    WorkDecisionRequest,
    WorkDecisionResult,
)
from app.services import current_settlement
from app.store import admin_work, review_row, store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["后台"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


@router.get("/admin/reviews", response_model=Envelope[AdminReviewQueue], summary="审核队列：挂牌 + 评语")
def review_queue(admin: AdminDep) -> Envelope[AdminReviewQueue]:
    pending = [admin_work(work) for work in store.works.values() if work.status == "pending"]
    reviews = [
        review_row(row, store.works, store.accounts) for row in store.reviews
    ][:50]
    return Envelope(data=AdminReviewQueue(works=pending, reviews=reviews))


@router.post("/admin/works/{workId}/review", response_model=Envelope[WorkDecisionResult], summary="作品过审 / 驳回")
def decide_work(workId: str, payload: WorkDecisionRequest, admin: AdminDep) -> Envelope[WorkDecisionResult]:
    record = store.works.get(workId)
    if record is None:
        raise not_found("作品不存在")
    record.status = "listed" if payload.approve else "rejected"
    record.rejectReason = None if payload.approve else (payload.reason or "内容不合规")
    return Envelope(data=WorkDecisionResult(workId=record.workId, status=record.status))


@router.post("/admin/reviews/{reviewId}", response_model=Envelope[ModerationResult], summary="评语隐藏 / 恢复")
def moderate_review(reviewId: str, payload: ModerationRequest, admin: AdminDep) -> Envelope[ModerationResult]:
    record = next((row for row in store.reviews if row.reviewId == reviewId), None)
    if record is None:
        raise not_found("评语不存在")
    record.status = "published" if payload.action == "restore" else "hidden"
    return Envelope(data=ModerationResult(reviewId=record.reviewId, status=record.status))


@router.patch("/admin/event", response_model=Envelope[EventConfigOut], summary="活动配置（开关盘 / 放榜 / 播报文案）")
def patch_event(payload: EventPatchRequest, admin: AdminDep) -> Envelope[EventConfigOut]:
    if payload.tradingEnabled is not None:
        runtime_flags.trading_enabled = payload.tradingEnabled
    if payload.awardsPublished is not None:
        runtime_flags.awards_published = payload.awardsPublished
    if payload.headline is not None:
        runtime_flags.headline = payload.headline
    if payload.pickOfTheDay is not None:
        runtime_flags.pick_of_the_day = payload.pickOfTheDay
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
def preview_settlement(admin: AdminDep) -> Envelope[Settlement]:
    return Envelope(data=current_settlement())
