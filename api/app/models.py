"""存储层记录模型。

字段与 db/schema.sql 一一对应；路由层只通过 Store 读写这些记录，
接真实数据库时替换 store 的实现即可，规则与路由不动。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

WorkStatus = Literal["pending", "listed", "rejected", "halted"]
InvestmentStatus = Literal["valid", "excluded"]
ReviewStatus = Literal["published", "hidden"]


class WorkRecord(BaseModel):
    workId: str
    number: str
    title: str
    description: str = ""
    category: str = "其他"
    coverUrl: str | None = None
    demoUrl: str
    videoUrl: str | None = None
    tokenPay: bool = False
    author: str
    authorId: str
    avatarUrl: str | None = None
    status: WorkStatus = "pending"
    # 只在作者本人与后台可见，公开接口不返回
    rejectReason: str | None = None
    haltedReason: str | None = None
    createdAt: str


class AccountRecord(BaseModel):
    """活动侧账户：只引用主站账号 id，不存密码、不存会话。"""

    accountId: str
    nickname: str
    avatarUrl: str | None = None
    # 百元大钞余额，单位元（1 张 = 100 元 = 100 票）
    balance: int = 0
    reallocationsUsed: int = 0
    createdAt: str
    # 防小号：注册时的设备指纹与 IP 哈希（IP 只存哈希，不留明文）
    deviceId: str | None = None
    ipHash: str | None = None
    # active=正常，frozen=命中风控暂停投票（金额保留，可人工解冻）
    status: Literal["active", "frozen"] = "active"
    riskFlags: list[str] = []


class InvestmentRecord(BaseModel):
    investmentId: str
    accountId: str
    workId: str
    # 单位元，必须是 100 的整数倍
    amount: int
    comment: str
    status: InvestmentStatus = "valid"
    excludedReason: str | None = None
    idempotencyKey: str | None = None
    createdAt: str
    # 防作弊：记录当时的来源与命中的可疑信号，结算时可整条剔除
    ipHash: str | None = None
    deviceId: str | None = None
    flags: list[str] = []


class ReviewRecord(BaseModel):
    reviewId: str
    accountId: str
    workId: str
    comment: str
    status: ReviewStatus = "published"
    createdAt: str


class ShareClaimRecord(BaseModel):
    accountId: str
    # 自然日（北京时间）
    day: str
    notes: int = 1
    createdAt: str


class FeedRecord(BaseModel):
    workId: str
    title: str
    number: str
    nickname: str
    avatarUrl: str | None = None
    createdAt: str


class AuditRecord(BaseModel):
    """所有敏感写操作的留痕：谁、在什么环境下、对什么做了什么。"""

    auditId: str
    action: str
    actorId: str | None = None
    target: str | None = None
    outcome: Literal["ok", "rejected"] = "ok"
    detail: str | None = None
    ipHash: str | None = None
    deviceId: str | None = None
    userAgent: str | None = None
    requestId: str | None = None
    createdAt: str


class ShareIntentRecord(BaseModel):
    """分享发钞的一次性凭证：先生成、再核销，防止直接刷接口。"""

    intentId: str
    accountId: str
    createdAt: str
    expiresAt: str
    usedAt: str | None = None
