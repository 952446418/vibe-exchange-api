"""路由注册表。新增模块就在这里挂一行。"""

from fastapi import APIRouter

from app.routers import (
    admin,
    admin_tokendance,
    auth,
    market,
    reviews,
    rewards,
    rulespage,
    tokendance,
    uploads,
    votes,
    works,
)

all_routers: list[APIRouter] = [
    auth.router,
    market.router,
    works.router,
    votes.router,
    reviews.router,
    rewards.router,
    rulespage.router,
    tokendance.router,
    admin.router,
    admin_tokendance.router,
    uploads.router,
]
