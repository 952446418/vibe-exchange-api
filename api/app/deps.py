"""公共依赖：活动校验、身份、幂等键、请求上下文。

身份解析顺序（生产）：
1. 活动签发的签名 token（`v1.<payload>.<sig>`）→ 验签、校验过期、取 accountId
2. 主站接入后：先验主站 ticket 再签发活动 token，本层不动
3. `dev:<accountId>` / `demo` 只在非生产且 `VIBE_ALLOW_DEV_TOKENS` 打开时可用，
   否则任何人都能改字符串冒充别人投票。生产启动会打告警并拒绝这类 token。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Path
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import EVENT_ID_ALIASES
from app.errors import forbidden, need_login, not_found
from app.models import AccountRecord
from app.schemas import ErrorEnvelope
from app.security import tokens
from app.security.context import CtxDep
from app.store import store

API_PREFIX = "/api/v1/events/{eventId}"

# 所有路由共用同一套错误响应声明：前端只认 { error: { code, message } }
ERROR_RESPONSES: dict[int | str, dict] = {
    400: {"model": ErrorEnvelope, "description": "参数或业务规则不通过"},
    401: {"model": ErrorEnvelope, "description": "未登录或登录态失效"},
    403: {"model": ErrorEnvelope, "description": "无权限"},
    404: {"model": ErrorEnvelope, "description": "资源不存在"},
    409: {"model": ErrorEnvelope, "description": "状态冲突（重复投票、锁仓、已收盘等）"},
    422: {"model": ErrorEnvelope, "description": "参数结构不合法（已统一包装，不使用默认 422）"},
    429: {"model": ErrorEnvelope, "description": "操作过于频繁，按 Retry-After 退避"},
}

DEMO_ACCOUNT_ID = "demo-investor"
ADMIN_ACCOUNT_ID = "admin"

bearer_scheme = HTTPBearer(
    auto_error=False, description="活动会话 token（v1.<payload>.<sig>）；开发环境兼容 dev:<accountId>"
)


def require_event(eventId: str = Path(description="活动 id，vibe-2026")) -> str:
    if eventId not in EVENT_ID_ALIASES:
        raise not_found("活动不存在")
    return eventId


def _resolve(token: str, ctx) -> tuple[AccountRecord, bool]:
    if not token:
        raise need_login()

    if token in {"demo"} or token.startswith("dev:"):
        if not tokens.dev_tokens_allowed():
            raise forbidden("开发用身份已关闭，请用活动会话 token")
        account_id = DEMO_ACCOUNT_ID if token == "demo" else token[4:].strip()
        if not account_id:
            raise need_login()
        account = store.account(
            account_id, None, device_id=ctx.deviceId, ip_hash=ctx.ipHash
        )
        return account, account_id == ADMIN_ACCOUNT_ID

    payload = tokens.verify(token)
    account_id = str(payload["sub"])
    account = store.account(account_id, None, device_id=ctx.deviceId, ip_hash=ctx.ipHash)
    is_admin = bool(payload.get("adm"))
    if is_admin:
        expected = tokens.admin_kid()
        if not expected or payload.get("adm_kid") != expected:
            raise forbidden("后台令牌已失效（后台升级或运营密钥已轮换），请重新登录")
    name = payload.get("adm_name")
    if is_admin and isinstance(name, str) and name.strip():
        # 后台令牌由多人共用一个密钥，署名挂在昵称上（统一前缀 admin/），_audit 直接读
        account = account.model_copy(update={"nickname": f"admin/{name.strip()}"})
    return account, is_admin


def current_identity(
    ctx: CtxDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> tuple[AccountRecord, bool]:
    token = credentials.credentials.strip() if credentials else ""
    return _resolve(token, ctx)


def current_account(
    identity: Annotated[tuple[AccountRecord, bool], Depends(current_identity)],
) -> AccountRecord:
    return identity[0]


def admin_account(
    identity: Annotated[tuple[AccountRecord, bool], Depends(current_identity)],
) -> AccountRecord:
    account, is_admin = identity
    if not is_admin:
        raise forbidden("需要运营后台权限")
    return account


def idempotency_key(
    value: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> str | None:
    return value.strip() if value and value.strip() else None


AccountDep = Annotated[AccountRecord, Depends(current_account)]
AdminDep = Annotated[AccountRecord, Depends(admin_account)]
IdempotencyDep = Annotated[str | None, Depends(idempotency_key)]
