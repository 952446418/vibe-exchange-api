"""应用装配：错误包、日志、CORS、健康检查、路由挂载。"""

from __future__ import annotations

import logging
import os
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.config import event_config, phase_at
from app.domain.clock import iso, now
from app.errors import ApiError
from app.routers import all_routers
from app.routers.uploads import MEDIA_DIR
from app.schemas import Envelope, Health

logger = logging.getLogger("vibe.api")

DESCRIPTION = (
    "LinkGen 主站负责账号与会话，本服务只做活动能力："
    "挂牌、百元大钞投票、改投、评语、分享发钞、榜单与结算。"
    "百元大钞只计票，TokenPay 算力另算，两者不混账。"
)

DEFAULT_ORIGINS = (
    "http://127.0.0.1:4318",
    "http://localhost:4318",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


def create_app() -> FastAPI:
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=os.getenv("LOG_LEVEL", "INFO").upper(),
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

    app = FastAPI(
        title="2026 Vibe 年度小赏 · 活动后端",
        version=__version__,
        description=DESCRIPTION,
        openapi_url="/openapi.json",
        docs_url="/docs",
        redoc_url=None,
    )

    origins = [
        item.strip()
        for item in os.getenv("CORS_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
        if item.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )

    # —— 统一错误包 ——

    @app.exception_handler(ApiError)
    async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 不用 FastAPI 默认的 422 + 英文数组，前端只认 { error: { code, message } }
        logger.info("参数校验失败: %s", exc.errors()[:2])
        return JSONResponse(
            status_code=400,
            content={"error": {"code": "INVALID_ARGUMENT", "message": "请求参数格式不正确，请检查后重试"}},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        message = "接口不存在" if exc.status_code == 404 else str(exc.detail)
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": message}})

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未捕获异常 %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "服务开小差了，请稍后重试"}},
        )

    # —— 访问日志 ——

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        cost = (time.perf_counter() - started) * 1000
        logger.info(
            "%s %s -> %s %.1fms", request.method, request.url.path, response.status_code, cost
        )
        return response

    # —— 健康检查（不在活动前缀下）——

    @app.get("/health", response_model=Envelope[Health], tags=["运维"], summary="健康检查")
    def health() -> Envelope[Health]:
        current = now()
        return Envelope(
            data=Health(
                ok=True,
                eventId=event_config.event_id,
                phase=phase_at(current),
                version=__version__,
            )
        )

    for router in all_routers:
        app.include_router(router)

    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")

    return app


app = create_app()


def main() -> None:
    import uvicorn

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "info").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    uvicorn.run(
        "app.main:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "4317")),
        reload=os.getenv("RELOAD", "") == "1",
    )


if __name__ == "__main__":
    main()
