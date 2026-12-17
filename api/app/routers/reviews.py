"""评语：只评不投。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import API_PREFIX, ERROR_RESPONSES, AccountDep, IdempotencyDep, require_event
from app.domain.rules import assert_comment
from app.errors import not_found
from app.schemas import CommentRequest, Envelope, ReviewCreated
from app.store import store

router = APIRouter(
    prefix=API_PREFIX,
    tags=["评语"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


@router.post("/works/{workId}/reviews", response_model=Envelope[ReviewCreated], summary="只评不投")
def create_review(
    workId: str,
    payload: CommentRequest,
    account: AccountDep,
    key: IdempotencyDep = None,
) -> Envelope[ReviewCreated]:
    if workId not in store.works:
        raise not_found("作品不存在")
    comment = payload.comment.strip()
    assert_comment(comment)
    record = store.add_review(
        account_id=account.accountId, work_id=workId, comment=comment, idempotency_key=key
    )
    return Envelope(data=ReviewCreated(reviewId=record.reviewId, status=record.status))
