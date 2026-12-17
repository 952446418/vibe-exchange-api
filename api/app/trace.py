"""请求级追踪号。

前端契约里每条成功响应都带 requestId（原型仓库 schema.d.ts 如此），
我们照做，顺便让日志和响应能对上号。
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar

_request_id: ContextVar[str] = ContextVar("request_id", default="")


def new_request_id() -> str:
    value = uuid.uuid4().hex
    _request_id.set(value)
    return value


def current_request_id() -> str:
    return _request_id.get() or new_request_id()
