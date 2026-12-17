"""Day 1 存储：进程内内存实现，接口形状与 db/schema.sql 对齐。

接真实数据库时只替换本文件的读写实现（保持方法签名），规则层与路由层不动。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from app.config import beijing_day, event_config
from app.domain.clock import iso, now
from app.models import (
    AccountRecord,
    AuditRecord,
    FeedRecord,
    InvestmentRecord,
    ReviewRecord,
    ShareClaimRecord,
    ShareIntentRecord,
    UserEventRecord,
    UserIdentityRecord,
    WorkRecord,
)
from app.schemas import Holding, PublicWorkStatus, ReviewRow, Work, WorkAdmin

categories: list[str] = [
    "AI 工具",
    "AI 游戏",
    "Agent 工作台",
    "视频",
    "办公",
    "Personal Agent",
    "情感陪伴",
    "其他",
]

# 12 件演示作品，覆盖各分类，避免大厅空着
_SEED: list[tuple[str, str, str, str, bool]] = [
    ("猫猫驾驶舱", "阿木", "AI 游戏", "让猫咪当你的副驾，用声音驾驶飞船穿过星云。", False),
    ("浮岛书店", "林一", "AI 工具", "把读过的书，变成一座可以慢慢逛的云上书店。", False),
    ("唱片时光机", "小磁带", "其他", "把一段回忆压成一张会唱歌的私人唱片。", True),
    ("鲸落之前", "一颗蓝莓", "视频", "一头鲸鱼回到夜空的最后五分钟。", False),
    ("像素小助手", "椰子汽水", "办公", "在复古电脑里整理一天的灵感碎片。", False),
    ("开往云端", "北川", "视频", "用童年记忆生成一段穿过青山的火车旅程。", False),
    ("大鹅下班了", "栗子", "AI 游戏", "带办公室的大鹅准时打卡下班。", False),
    ("听见颜色", "小卷", "其他", "把照片的色彩翻译成音乐。", True),
    ("竹林电台", "半糖", "Personal Agent", "收听小熊猫的森林晚安故事。", False),
    ("调色板", "冬青", "AI 工具", "上传风景照，提取一套适合海报的主题色。", False),
    ("手帐", "小满", "办公", "将一天的碎片笔记整理成插画日记。", False),
    ("小队", "西柚", "AI 游戏", "指挥三只小机器人合作修好飞船。", False),
]


class Store:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.accounts: dict[str, AccountRecord] = {}
        self.works: dict[str, WorkRecord] = {}
        # key: (accountId, workId) -> amount
        self.holdings: dict[tuple[str, str], int] = {}
        self.investments: list[InvestmentRecord] = []
        self.reviews: list[ReviewRecord] = []
        self.feed: list[FeedRecord] = []
        self.share_claims: list[ShareClaimRecord] = []
        self.share_intents: dict[str, ShareIntentRecord] = {}
        self.audit: list[AuditRecord] = []
        # 设备指纹 → 账号集合，用于查「一台设备开了几个号」
        self.devices: dict[str, set[str]] = {}
        # 外部身份 (provider, external_id) → 绑定记录，指向我们自己的 uid
        self.identities: dict[tuple[str, str], UserIdentityRecord] = {}
        self.user_events: list[UserEventRecord] = []
        self.idempotency: dict[str, object] = {}
        self._seed()

    def _seed(self) -> None:
        stamp = iso(now())
        for index, (title, author, category, description, token_pay) in enumerate(_SEED, start=1):
            seq = f"{index:03d}"
            self.works[f"w-{seq}"] = WorkRecord(
                workId=f"w-{seq}",
                number=f"VIBE-{seq}",
                title=title,
                description=description,
                category=category,
                coverUrl=None,
                demoUrl="https://example.com/",
                videoUrl=None,
                tokenPay=token_pay,
                author=author,
                authorId=f"creator-{index}",
                avatarUrl=None,
                status="listed",
                createdAt=stamp,
            )

    # —— 账户 ——

    def account(
        self,
        account_id: str,
        nickname: str | None = None,
        *,
        device_id: str | None = None,
        ip_hash: str | None = None,
        source: str = "local",
        avatar_url: str | None = None,
    ) -> AccountRecord:
        record = self.accounts.get(account_id)
        if record is None:
            record = AccountRecord(
                accountId=account_id,
                nickname=nickname or f"投资人{account_id[-4:]}",
                avatarUrl=avatar_url,
                balance=event_config.initial_notes * event_config.note_value,
                reallocationsUsed=0,
                createdAt=iso(now()),
                deviceId=device_id,
                ipHash=ip_hash,
                source=source,  # type: ignore[arg-type]
                lastSeenAt=iso(now()),
            )
            self.accounts[account_id] = record
            if device_id:
                self.devices.setdefault(device_id, set()).add(account_id)
        else:
            if nickname and record.nickname != nickname:
                record.nickname = nickname
            if avatar_url and not record.avatarUrl:
                record.avatarUrl = avatar_url
            if device_id and record.deviceId is None:
                record.deviceId = device_id
                self.devices.setdefault(device_id, set()).add(account_id)
        return record

    def accounts_on_device(self, device_id: str) -> set[str]:
        return set(self.devices.get(device_id, set()))

    # —— 用户身份（我们自己的 uid ←→ 外部身份）——

    def uid_for_identity(self, provider: str, external_id: str) -> str | None:
        record = self.identities.get((provider, external_id))
        if record is None:
            return None
        return record.uid if record.uid in self.accounts else None

    def bind_identity(
        self,
        uid: str,
        provider: str,
        external_id: str,
        nickname: str | None = None,
    ) -> UserIdentityRecord:
        stamp = iso(now())
        key = (provider, external_id)
        record = self.identities.get(key)
        if record is None:
            record = UserIdentityRecord(
                uid=uid,
                provider=provider,
                externalId=external_id,
                nickname=nickname,
                createdAt=stamp,
                lastUsedAt=stamp,
            )
            self.identities[key] = record
        else:
            record.lastUsedAt = stamp
            if nickname:
                record.nickname = nickname
        return record

    def identities_of(self, uid: str) -> list[UserIdentityRecord]:
        return [row for row in self.identities.values() if row.uid == uid]

    def ensure_user(
        self,
        *,
        nickname: str,
        source: str,
        device_id: str | None = None,
        ip_hash: str | None = None,
        avatar_url: str | None = None,
    ) -> AccountRecord:
        """开一个新用户：uid 由我们自己生成，与外部 id 无关。"""
        uid = f"u-{uuid.uuid4().hex[:12]}"
        return self.account(
            uid,
            nickname,
            device_id=device_id,
            ip_hash=ip_hash,
            source=source,  # type: ignore[arg-type]
            avatar_url=avatar_url,
        )

    def touch_user(self, uid: str) -> None:
        record = self.accounts.get(uid)
        if record is not None:
            record.lastSeenAt = iso(now())

    def merge_users(self, keep_uid: str, drop_uid: str) -> AccountRecord:
        """把 drop 合并进 keep：身份、持仓、投票、评语、发钞记录全部迁移。

        余额口径：两个人各自领过一份初始 3 张，合并后只保留一份，
        否则「先本地注册、再绑主站」就能白拿两份额度。
        """
        keep = self.accounts[keep_uid]
        drop = self.accounts[drop_uid]
        if keep_uid == drop_uid or drop_uid not in self.accounts:
            return keep

        grant = event_config.initial_notes * event_config.note_value
        duplicate_grant = grant if (keep.initialGranted and drop.initialGranted) else 0

        keep.balance = max(0, keep.balance + drop.balance - duplicate_grant)
        keep.reallocationsUsed = max(keep.reallocationsUsed, drop.reallocationsUsed)
        keep.riskFlags = sorted(set(keep.riskFlags) | set(drop.riskFlags))
        if drop.status == "frozen":
            keep.status = "frozen"
        keep.createdAt = min(keep.createdAt, drop.createdAt)
        keep.lastSeenAt = max(filter(None, [keep.lastSeenAt, drop.lastSeenAt]), default=None)

        for (owner, work_id), amount in list(self.holdings.items()):
            if owner != drop_uid:
                continue
            del self.holdings[(owner, work_id)]
            self.set_holding(keep_uid, work_id, self.holding(keep_uid, work_id) + amount)

        for record in self.investments:
            if record.accountId == drop_uid:
                record.accountId = keep_uid
        for record in self.reviews:
            if record.accountId == drop_uid:
                record.accountId = keep_uid
        for claim in self.share_claims:
            if claim.accountId == drop_uid:
                claim.accountId = keep_uid
        for intent in self.share_intents.values():
            if intent.accountId == drop_uid:
                intent.accountId = keep_uid
        for key, identity in self.identities.items():
            if identity.uid == drop_uid:
                identity.uid = keep_uid

        drop_devices = [device for device, uids in self.devices.items() if drop_uid in uids]
        for device in drop_devices:
            self.devices[device].discard(drop_uid)
            self.devices[device].add(keep_uid)

        del self.accounts[drop_uid]
        return keep

    # —— 用户事件（分析用）——

    def add_event(
        self,
        uid: str,
        event_type: str,
        *,
        payload: dict[str, object] | None = None,
        ctx=None,
    ) -> UserEventRecord:
        record = UserEventRecord(
            eventId=str(uuid.uuid4()),
            uid=uid,
            type=event_type,
            payload=payload,
            ipHash=getattr(ctx, "ipHash", None),
            deviceId=getattr(ctx, "deviceId", None),
            userAgent=getattr(ctx, "userAgent", None),
            requestId=getattr(ctx, "requestId", None),
            createdAt=iso(now()),
        )
        self.user_events.insert(0, record)
        if len(self.user_events) > 20000:
            del self.user_events[20000:]
        return record

    def user_stats(self, uid: str) -> dict[str, int]:
        return {
            "investedWorks": self.distinct_holdings(uid),
            "votesCast": sum(
                1 for inv in self.investments if inv.accountId == uid and inv.status == "valid"
            ),
            "notesSpent": sum(
                inv.amount for inv in self.investments if inv.accountId == uid and inv.status == "valid"
            ),
            "reviewsWritten": sum(1 for row in self.reviews if row.accountId == uid),
            "sharesClaimed": sum(1 for row in self.share_claims if row.accountId == uid),
            "worksSubmitted": sum(1 for work in self.works.values() if work.authorId == uid),
        }

    # —— 审计 ——

    def add_audit(self, record: AuditRecord) -> AuditRecord:
        self.audit.insert(0, record)
        if len(self.audit) > 5000:
            del self.audit[5000:]
        return record

    def audit_page(self, *, limit: int = 50, action: str | None = None) -> list[AuditRecord]:
        rows = [row for row in self.audit if not action or row.action == action]
        return rows[:limit]

    # —— 分享发钞凭证 ——

    def create_share_intent(self, *, account_id: str, ttl_seconds: int) -> ShareIntentRecord:
        stamp = now()
        record = ShareIntentRecord(
            intentId=str(uuid.uuid4()),
            accountId=account_id,
            createdAt=iso(stamp),
            expiresAt=iso(stamp + timedelta(seconds=ttl_seconds)),
        )
        self.share_intents[record.intentId] = record
        return record

    def redeem_share_intent(self, intent_id: str, account_id: str) -> ShareIntentRecord | None:
        record = self.share_intents.get(intent_id)
        if record is None or record.accountId != account_id or record.usedAt is not None:
            return None
        if record.expiresAt <= iso(now()):
            return None
        record.usedAt = iso(now())
        return record

    # —— 持仓 ——

    def holding(self, account_id: str, work_id: str) -> int:
        return self.holdings.get((account_id, work_id), 0)

    def holdings_of(self, account_id: str) -> list[Holding]:
        return [
            Holding(workId=work_id, amount=amount)
            for (owner, work_id), amount in self.holdings.items()
            if owner == account_id and amount > 0
        ]

    def distinct_holdings(self, account_id: str) -> int:
        return sum(1 for (owner, _), amount in self.holdings.items() if owner == account_id and amount > 0)

    def set_holding(self, account_id: str, work_id: str, amount: int) -> None:
        if amount > 0:
            self.holdings[(account_id, work_id)] = amount
        else:
            self.holdings.pop((account_id, work_id), None)

    def votes_for(self, work_id: str) -> int:
        return sum(
            inv.amount
            for inv in self.investments
            if inv.workId == work_id and inv.status == "valid"
        )

    # —— 写入 ——

    def add_investment(
        self,
        *,
        account_id: str,
        work_id: str,
        amount: int,
        comment: str,
        idempotency_key: str | None = None,
        ip_hash: str | None = None,
        device_id: str | None = None,
        flags: list[str] | None = None,
    ) -> InvestmentRecord:
        stamp = iso(now())
        record = InvestmentRecord(
            investmentId=str(uuid.uuid4()),
            accountId=account_id,
            workId=work_id,
            amount=amount,
            comment=comment,
            status="valid",
            idempotencyKey=idempotency_key,
            createdAt=stamp,
            ipHash=ip_hash,
            deviceId=device_id,
            flags=list(flags or []),
        )
        self.investments.append(record)
        self.set_holding(account_id, work_id, self.holding(account_id, work_id) + amount)

        work = self.works.get(work_id)
        account = self.accounts.get(account_id)
        if work is not None and account is not None:
            self.feed.insert(
                0,
                FeedRecord(
                    workId=work.workId,
                    title=work.title,
                    number=work.number,
                    nickname=account.nickname,
                    avatarUrl=account.avatarUrl,
                    createdAt=stamp,
                ),
            )
            del self.feed[50:]
        return record

    def add_review(
        self, *, account_id: str, work_id: str, comment: str, idempotency_key: str | None = None
    ) -> ReviewRecord:
        if idempotency_key:
            cached = self.idempotency.get(f"review:{account_id}:{idempotency_key}")
            if isinstance(cached, ReviewRecord):
                return cached
        record = ReviewRecord(
            reviewId=str(uuid.uuid4()),
            accountId=account_id,
            workId=work_id,
            comment=comment,
            status="published",
            createdAt=iso(now()),
        )
        self.reviews.insert(0, record)
        if idempotency_key:
            self.idempotency[f"review:{account_id}:{idempotency_key}"] = record
        return record

    def add_share_claim(self, *, account_id: str, notes: int = 1) -> ShareClaimRecord:
        record = ShareClaimRecord(
            accountId=account_id,
            day=beijing_day(now()),
            notes=notes,
            createdAt=iso(now()),
        )
        self.share_claims.append(record)
        return record

    def share_claims_today(self, account_id: str) -> int:
        today = beijing_day(now())
        return sum(
            1
            for claim in self.share_claims
            if claim.accountId == account_id and claim.day == today
        )

    # —— 序列化 ——

    def next_number(self) -> str:
        return f"VIBE-{len(self.works) + 1:03d}"


def public_status(status: str) -> PublicWorkStatus:
    """内部四态 → 公开三态：rejected/halted 对外一律说 paused，不吐原因。"""
    if status == "listed":
        return "listed"
    if status == "pending":
        return "pending"
    return "paused"


def public_work(record: WorkRecord) -> Work:
    return Work(
        workId=record.workId,
        number=record.number,
        title=record.title,
        description=record.description,
        category=record.category,
        coverUrl=record.coverUrl,
        demoUrl=record.demoUrl,
        videoUrl=record.videoUrl,
        tokenPay=record.tokenPay,
        author=record.author,
        authorId=record.authorId,
        avatarUrl=record.avatarUrl,
        status=public_status(record.status),
        createdAt=record.createdAt,
    )


def admin_work(record: WorkRecord) -> WorkAdmin:
    return WorkAdmin(
        **public_work(record).model_dump(),
        rejectReason=record.rejectReason,
        haltedReason=record.haltedReason,
    )


def review_row(record: ReviewRecord, works: dict[str, WorkRecord], accounts: dict[str, AccountRecord]) -> ReviewRow:
    work = works.get(record.workId)
    account = accounts.get(record.accountId)
    return ReviewRow(
        reviewId=record.reviewId,
        workId=record.workId,
        title=work.title if work else "",
        number=work.number if work else "",
        nickname=account.nickname if account else "",
        avatarUrl=account.avatarUrl if account else None,
        comment=record.comment,
        createdAt=record.createdAt,
    )


store = Store()
