"""存储层出口：接真实数据库时新增 database.py，并在这里换实现。"""

from app.store.memory import admin_work, categories, public_work, review_row, store

__all__ = ["store", "categories", "public_work", "admin_work", "review_row"]
