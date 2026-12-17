"""公共依赖：活动校验、身份、幂等键。

身份目前只认 mock token（与前端联调用）：
    Authorization: Bearer dev:<accountId>   → 以该 id 建号
    Authorization: Bearer demo              → 演示投资人
    Authorization: Bearer dev:admin         → 运营后台
接主站后只替换 current_account 一个函数：拿主站 JWT / 一次性 ticket 验签，
取 web_accounts.id 或 users.openid 作为 accountId，其余路由不动。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import EVENT_ID_ALIASES
from app.errors import forbidden, need_login, not_found
from app.models import AccountRecord
from app.schemas import ErrorEnvelope
from app.store.memory import store

API_PREFIX = "/api/v1/events/{eventId}"

# 所有路由共用同一套错误响应声明：前端只认 { error: { code, message } }
ERROR_RESPONSES: dict[int | str, dict] = {
    400: {"model": ErrorEnvelope, "description": "参数或业务规则不通过"},
    401: {"model": ErrorEnvelope, "description": "未登录或登录态失效"},
    403: {"model": ErrorEnvelope, "description": "无权限"},
    404: {"model": ErrorEnvelope, "description": "资源不存在"},
    409: {"model": ErrorEnvelope, "description": "状态冲突（重复投票、锁仓、已收盘等）"},
    422: {"model": ErrorEnvelope, "description": "参数结构不合法（已统一包装，不使用默认 422）"},
}

DEMO_ACCOUNT_ID = "demo-investor"
ADMIN_ACCOUNT_ID = "admin"

bearer_scheme = HTTPBearer(
    auto_error=False, description="主站登录态换来的活动 token（当前为 dev:<accountId>）"
)


def require_event(eventId: str = Path(description="活动 id，vibe-2026")) -> str:
    if eventId not in EVENT_ID_ALIASES:
        raise not_found("活动不存在")
    return eventId


def current_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> AccountRecord:
    token = credentials.credentials.strip() if credentials else ""
    if not token:
        raise need_login()
    if token == "demo":
        return store.account(DEMO_ACCOUNT_ID, "演示投资人")
    if token.startswith("dev:"):
        account_id = token[4:].strip()
        if not account_id:
            raise need_login()
        return store.account(account_id)
    # TODO(接主站): 验签主站 JWT / ticket，取 who.id 作为 accountId
    raise need_login()


def admin_account(account: Annotated[AccountRecord, Depends(current_account)]) -> AccountRecord:
    if account.accountId != ADMIN_ACCOUNT_ID:
        raise forbidden("需要运营后台权限")
    return account


def idempotency_key(
    value: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> str | None:
    return value.strip() if value and value.strip() else None


AccountDep = Annotated[AccountRecord, Depends(current_account)]
AdminDep = Annotated[AccountRecord, Depends(admin_account)]
IdempotencyDep = Annotated[str | None, Depends(idempotency_key)]
