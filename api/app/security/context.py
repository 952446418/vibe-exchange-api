"""请求上下文：IP 哈希、设备指纹、UA、requestId。

原始 IP 不落库：只存 HMAC 后的短哈希，既能做「同 IP 多账号」比对，又不留个人信息。
设备指纹来自前端 `X-Device-Id`（localStorage 里生成的随机 id），拿不到就退化成 IP 哈希。
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from app.trace import current_request_id


def _salt() -> bytes:
    return os.getenv("VIBE_SESSION_SECRET", "dev-only-insecure-session-secret").encode()


def _client_ip(request: Request) -> str:
    """nginx 反代后取 X-Forwarded-For 第一跳；直连时用 socket 地址。

    `VIBE_TRUST_PROXY=0` 时不看 XFF，避免有人伪造头洗掉 IP。
    """
    trust = os.getenv("VIBE_TRUST_PROXY", "1").strip().lower() not in {"0", "false", "no"}
    if trust:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            return real
    return request.client.host if request.client else "unknown"


def ip_hash(value: str) -> str:
    return hmac.new(_salt(), value.encode(), hashlib.sha256).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class RequestCtx:
    ipHash: str
    userAgent: str
    deviceId: str | None
    requestId: str

    @property
    def device(self) -> str:
        """没有设备指纹时退化成 IP 哈希，保证聚类信号不会完全失效。"""
        return self.deviceId or f"ip:{self.ipHash}"


def request_ctx(
    request: Request,
    device_id: Annotated[str | None, Header(alias="X-Device-Id")] = None,
) -> RequestCtx:
    device = (device_id or "").strip()[:64] or None
    return RequestCtx(
        ipHash=ip_hash(_client_ip(request)),
        userAgent=(request.headers.get("user-agent", "") or "")[:200],
        deviceId=device,
        requestId=current_request_id(),
    )


CtxDep = Annotated[RequestCtx, Depends(request_ctx)]
