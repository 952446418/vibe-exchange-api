"""统一错误码。

前端只消费 { error: { code, message } }，message 可直接展示给用户。
业务校验一律走这里，不要用 FastAPI 默认的 422 结构，否则前端提示会变成英文。
"""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def need_login() -> ApiError:
    return ApiError("NEED_LOGIN", "请先用 LinkGen 主站账号登录", 401)


def forbidden(message: str = "没有权限") -> ApiError:
    return ApiError("FORBIDDEN", message, 403)


def not_found(message: str = "内容不存在") -> ApiError:
    return ApiError("NOT_FOUND", message, 404)


def invalid(message: str, code: str = "INVALID_ARGUMENT") -> ApiError:
    return ApiError(code, message, 400)


def conflict(message: str, code: str = "CONFLICT") -> ApiError:
    return ApiError(code, message, 409)


def closed(message: str = "本期活动已结束") -> ApiError:
    return ApiError("EVENT_CLOSED", message, 409)
