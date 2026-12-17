"""会话：用主站登录态换活动会话。

现在只回显 mock token，方便前端在接主站前跑通链路。
接主站后这里改成：校验主站 JWT → 建/取 event_accounts → 签发活动短期 token。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import API_PREFIX, ERROR_RESPONSES, AccountDep, require_event
from app.schemas import Envelope, Session

router = APIRouter(
    prefix=API_PREFIX,
    tags=["会话"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


@router.post("/auth/session", response_model=Envelope[Session], summary="用主站登录态换活动会话")
def auth_session(account: AccountDep) -> Envelope[Session]:
    return Envelope(
        data=Session(
            token=f"dev:{account.accountId}",
            userId=account.accountId,
            nickname=account.nickname,
            balance=account.balance,
        )
    )
