"""每日 12:00 榜单快照。

为什么需要：锁仓期（12/28–12/30）公开榜单只回数量不回顺序，运营和结算要看
「每一天 12:00 那一刻的盘子」，另外 12/31 放榜后万一有人质疑，得有当时的原始记录。

实现要点：
- 快照按**北京自然日**做主键，一天一张，重复触发不会覆盖（`save_rank_snapshot` 幂等）。
- 两个 uvicorn worker 都会跑这个循环，靠主键冲突让后到的直接读到已有结果，
  不引入锁、也不做 leader 选举。
- 快照里带票数（内部口径），公开接口永远拿不到这张表。
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from app.config import CN, beijing_day, phase_at
from app.domain.clock import iso, now
from app.store import store

logger = logging.getLogger("vibe.snapshot")

SNAPSHOT_HOUR = int(os.getenv("VIBE_SNAPSHOT_HOUR", "12"))
SNAPSHOT_MINUTE = int(os.getenv("VIBE_SNAPSHOT_MINUTE", "0"))


def snapshot_enabled() -> bool:
    raw = os.getenv("VIBE_SNAPSHOT_ENABLED", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def build_payload(current) -> dict[str, Any]:
    """结算口径 + 每件作品的票数，全部按票数降序；不含任何对外展示限制。"""
    from app.services import current_settlement

    works = []
    for work in store.list_works():
        if work.status != "listed":
            continue
        works.append(
            {
                "workId": work.workId,
                "number": work.number,
                "title": work.title,
                "category": work.category,
                "authorId": work.authorId,
                "votes": store.votes_for(work.workId),
            }
        )
    works.sort(key=lambda row: (-row["votes"], row["workId"]))

    settlement = current_settlement()
    # 运营账号（admin）也会在库里留一条记录，但它不是投资人：
    # 算进参与人数和未投余额，会让「还有多少人没投」这个判断整体偏一格
    accounts = {
        uid: account for uid, account in store.account_map().items() if uid != "admin"
    }
    return {
        "day": beijing_day(current),
        "takenAt": iso(current),
        "phase": phase_at(current),
        "listed": store.count_works(status="listed"),
        "participants": len(accounts),
        # 还没投出去的余额（元）：用来判断「最后一天会不会有一波集中投票」
        "untouchedBalance": sum(account.balance for account in accounts.values()),
        "works": works,
        "settlement": settlement.model_dump(),
    }


def take_snapshot(day: str | None = None, at=None) -> dict[str, Any]:
    """打一张快照；当天已有就返回已有的那张。"""
    current = at or now()
    target_day = day or beijing_day(current)
    existing = store.get_rank_snapshot(target_day)
    if existing is not None:
        return existing
    payload = build_payload(current)
    saved = store.save_rank_snapshot(target_day, phase_at(current), payload, iso(current))
    logger.info(
        "榜单快照已生成 day=%s phase=%s 作品=%s 参与人=%s",
        target_day,
        payload["phase"],
        payload["listed"],
        payload["participants"],
    )
    return saved


def maybe_take_snapshot(at=None) -> dict[str, Any] | None:
    """到点才打：只在投票期/锁仓期，且北京时间过了今日 12:00。"""
    current = at or now()
    if phase_at(current) not in {"voting", "locked"}:
        return None
    local = current.astimezone(CN)
    if (local.hour, local.minute) < (SNAPSHOT_HOUR, SNAPSHOT_MINUTE):
        return None
    day = beijing_day(current)
    if store.get_rank_snapshot(day) is not None:
        return None
    return take_snapshot(day, current)


async def snapshot_loop(interval_seconds: int = 30) -> None:
    """常驻任务：每 30 秒看一次表，到点就打一张。异常吞掉，不能拖垮 API。"""
    logger.info(
        "榜单快照任务已启动：每日 %02d:%02d（北京时间）", SNAPSHOT_HOUR, SNAPSHOT_MINUTE
    )
    while True:
        try:
            maybe_take_snapshot()
        except asyncio.CancelledError:  # pragma: no cover - 关闭时正常退出
            raise
        except Exception:  # noqa: BLE001 - 定时任务不能因为一次失败就死
            logger.exception("榜单快照失败，下一轮重试")
        await asyncio.sleep(interval_seconds)
