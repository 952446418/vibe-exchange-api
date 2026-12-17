"""数据库层：表结构 + 连接 + 初始化。

生产：`DATABASE_URL=postgresql+psycopg://user:pass@db:5432/vibe`
测试：`DATABASE_URL=sqlite+pysqlite:///:memory:`
"""

from app.db.session import (
    configure,
    database_url,
    engine,
    reset_engine,
    session,
)

__all__ = ["configure", "database_url", "engine", "reset_engine", "session"]
