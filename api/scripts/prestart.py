"""容器启动前的一次性初始化：建表 + 空库灌种子。

设计约束：
- 幂等：重复执行只补建缺失表、库里已有作品就不再灌种子；
- 绝不 drop：`store.reset()` 只给单测用，线上永远不调用；
- 可等待：数据库刚起来时连接会失败，这里重试若干次再放弃，
  避免 compose 的 depends_on 判定不严导致容器反复重启。
"""

from __future__ import annotations

import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("vibe.prestart")


def main() -> int:
    from app.config import EVENT_ID, event_config
    from app.db.session import database_url
    from app.security import tokens
    from app.store import store
    from app.store.sql import SqlStore

    if not isinstance(store._impl, SqlStore):  # noqa: SLF001
        log.error("当前存储不是 SQL（VIBE_STORE=%s），prestart 只用于数据库部署", os.getenv("VIBE_STORE"))
        return 2
    if not database_url():
        log.error("未配置 DATABASE_URL")
        return 2

    log.info("事件 %s，开盘 %s，收盘 %s", EVENT_ID, event_config.opens_at, event_config.close_at)
    tokens.assert_configured()

    last: Exception | None = None
    for attempt in range(1, 31):
        try:
            store.bootstrap()
            log.info("数据库就绪：表已建齐，作品数 %s", store.count_works())
            return 0
        except Exception as exc:  # 数据库还没起来
            last = exc
            log.warning("第 %s 次初始化失败，2 秒后重试：%s", attempt, exc)
            time.sleep(2)
    log.error("初始化放弃：%s", last)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
