"""接口出入参模型。这里是前端类型的唯一来源：FastAPI 会据此生成 /openapi.json。

约定：
- 所有成功响应包一层 { "data": ... }（Envelope）
- 所有错误响应 { "error": { "code", "message" } }
- 公开接口不返回票数、金额、驳回原因；这些只在后台接口出现
"""

from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

WorkStatus = Literal["pending", "listed", "rejected", "halted"]
Phase = Literal["before_open", "voting", "locked", "closed"]


class Envelope(BaseModel, Generic[T]):
    data: T


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


# —— 作品 ——


class Work(BaseModel):
    workId: str
    number: str
    title: str
    description: str = ""
    category: str
    coverUrl: str | None = None
    demoUrl: str
    videoUrl: str | None = None
    tokenPay: bool = False
    author: str
    authorId: str
    avatarUrl: str | None = None
    status: WorkStatus
    createdAt: str


class WorkAdmin(Work):
    rejectReason: str | None = None
    haltedReason: str | None = None


class WorkPage(BaseModel):
    items: list[Work]
    total: int
    nextCursor: str | None = None


class CreateWorkResult(BaseModel):
    workId: str
    number: str
    status: WorkStatus


class EditWorkResult(BaseModel):
    workId: str
    status: WorkStatus


class SubmitWorkRequest(BaseModel):
    title: str = ""
    description: str = ""
    category: str = "其他"
    coverUrl: str | None = None
    demoUrl: str = ""
    videoUrl: str | None = None
    tokenPay: bool = False


class EditWorkRequest(BaseModel):
    title: str | None = None
    description: str | None = None
    category: str | None = None
    coverUrl: str | None = None
    demoUrl: str | None = None
    videoUrl: str | None = None
    tokenPay: bool | None = None


# —— 行情 ——


class Market(BaseModel):
    listed: int
    headline: str
    asOf: str
    categories: list[str]
    phase: Phase


class FeedItem(BaseModel):
    workId: str
    title: str
    number: str
    nickname: str
    avatarUrl: str | None = None
    createdAt: str


class Feed(BaseModel):
    items: list[FeedItem]


class RankedRow(BaseModel):
    rank: int
    workId: str
    number: str
    title: str
    category: str
    author: str
    # 公开页不显示票数与金额，恒为 null
    votes: int | None = None


class InvestorRow(BaseModel):
    rank: int
    accountId: str
    nickname: str
    investedWorks: int
    balance: int | None = None


class ReviewRow(BaseModel):
    reviewId: str
    workId: str
    title: str
    number: str
    nickname: str
    avatarUrl: str | None = None
    comment: str
    createdAt: str


class Rankings(BaseModel):
    asOf: str
    hidden: bool = False
    board: str = "main"
    items: list[RankedRow] = Field(default_factory=list)
    investors: list[InvestorRow] = Field(default_factory=list)
    reviews: list[ReviewRow] = Field(default_factory=list)


# —— 投票 / 钱包 ——


class Holding(BaseModel):
    workId: str
    amount: int


class InvestRequest(BaseModel):
    amount: float | None = None
    comment: str = ""


class InvestResult(BaseModel):
    balance: int
    investedWorks: int
    diversified: bool
    reallocationsUsed: int
    state: Literal["accepted"] = "accepted"


class Wallet(BaseModel):
    balance: int
    investedWorks: int
    reallocationsUsed: int
    reallocationLimit: int
    holdings: list[Holding] = Field(default_factory=list)


class ReallocateRequest(BaseModel):
    fromWorkId: str = ""
    toWorkId: str | None = None
    amount: float | None = None


class CommentRequest(BaseModel):
    comment: str = ""


class ReviewCreated(BaseModel):
    reviewId: str
    status: Literal["published", "hidden"]


class ShareClaimResult(BaseModel):
    granted: int
    todayGranted: int
    dailyLimit: int
    balance: int


class UploadRequest(BaseModel):
    # 前端传 base64：{ data, type: "image" | "video" }
    data: str = ""
    type: str = "image"


class UploadResult(BaseModel):
    url: str


# —— 会话 ——


class Session(BaseModel):
    token: str
    userId: str
    nickname: str
    balance: int


# —— 收盘 ——


class CreatorAward(BaseModel):
    workId: str
    rank: int
    votes: int
    # 占总奖金池比例
    share: float


class InvestorHit(BaseModel):
    rank: int
    workId: str
    amount: int
    subShare: float


class InvestorAward(BaseModel):
    accountId: str
    share: float
    hits: list[InvestorHit] = Field(default_factory=list)


class SettlementRanked(BaseModel):
    rank: int
    workId: str
    votes: int


class Settlement(BaseModel):
    ranked: list[SettlementRanked] = Field(default_factory=list)
    creators: list[CreatorAward] = Field(default_factory=list)
    investors: list[InvestorAward] = Field(default_factory=list)
    # 校验用：应等于 0.7
    creatorTotal: float = 0.0
    # 校验用：应等于 0.3（Top5 无人持有时为 0，剩余部分按合作方口径处理）
    investorTotal: float = 0.0


class Awards(BaseModel):
    published: bool
    items: list[CreatorAward] = Field(default_factory=list)


class InvestorReport(BaseModel):
    investedWorks: int
    inviteCode: str
    link: str


class WorkReport(BaseModel):
    workId: str
    number: str
    title: str
    investors: int
    # 我在这件作品上的投票笔数（不含票数）
    mine: int


# —— 后台 ——


class AdminReviewQueue(BaseModel):
    works: list[WorkAdmin] = Field(default_factory=list)
    reviews: list[ReviewRow] = Field(default_factory=list)


class WorkDecisionRequest(BaseModel):
    approve: bool = False
    reason: str | None = None


class WorkDecisionResult(BaseModel):
    workId: str
    status: WorkStatus


class ModerationRequest(BaseModel):
    action: Literal["hide", "restore"] = "hide"


class ModerationResult(BaseModel):
    reviewId: str
    status: Literal["published", "hidden"]


class EventPatchRequest(BaseModel):
    tradingEnabled: bool | None = None
    awardsPublished: bool | None = None
    headline: str | None = None
    pickOfTheDay: str | None = None


class EventConfigOut(BaseModel):
    tradingEnabled: bool
    awardsPublished: bool
    headline: str
    pickOfTheDay: str
    phase: Phase


class Health(BaseModel):
    ok: bool
    eventId: str
    phase: Phase
    version: str
