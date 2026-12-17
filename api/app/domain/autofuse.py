"""异动自动熔断：某件作品在短时间内的可疑票占比过高，自动停牌等人工复核。

为什么要有它：风控信号（`app/security/risk.py`）只标记不拦，正常活动里没问题；
但「一批小号在十分钟内集中给同一件作品投票」这种攻击，等人工盯到就已经刷完了。
所以加一层自动止血：命中阈值就把作品挂成「异动停牌复核中」，停止注资入口，
运营复核后要么恢复上架、要么保持停牌并逐条剔除。

刻意保守：样本不够不停、比例不够不停，宁可漏判也不要在开盘高峰误伤热门作品。
"""

from __future__ import annotations

from datetime import datetime

from app.domain.clock import now as _now

# 观察窗口：半小时
WINDOW_SECONDS = 30 * 60
# 至少这么多条有效投票才判断，否则样本太小（比如 2 票里 1 票可疑）
MIN_SAMPLES = 6
# 可疑票占比到这个比例才停
RATIO = 0.6
# 且可疑票至少来自这么多个不同账号，避免单人大额刷票被当成集体攻击
MIN_FLAGGED_ACCOUNTS = 4


def _stamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def evaluate(work_id: str, store, *, moment: datetime | None = None) -> tuple[bool, str]:
    """看这件作品最近的票是否异常，返回 (是否该停牌, 停牌原因)。"""
    moment = moment or _now()
    recent = []
    for inv in store.list_investments(work_id=work_id):
        if inv.status != "valid":
            continue
        if (moment - _stamp(inv.createdAt)).total_seconds() > WINDOW_SECONDS:
            continue
        recent.append(inv)

    if len(recent) < MIN_SAMPLES:
        return False, ""

    flagged = [inv for inv in recent if inv.flags]
    flagged_accounts = {inv.accountId for inv in flagged}
    ratio = len(flagged) / len(recent)
    if ratio < RATIO or len(flagged_accounts) < MIN_FLAGGED_ACCOUNTS:
        return False, ""

    kinds = sorted({flag for inv in flagged for flag in inv.flags})
    reason = (
        f"异动停牌复核中：近 {WINDOW_SECONDS // 60} 分钟内 {len(recent)} 票中 "
        f"{len(flagged)} 票命中可疑信号（{', '.join(kinds)}），涉及 {len(flagged_accounts)} 个账号"
    )
    return True, reason


def apply(work_id: str, store) -> str | None:
    """命中就停牌，返回停牌原因；没命中返回 None。只处理「已上架」的作品。"""
    work = store.get_work(work_id)
    if work is None or work.status != "listed":
        return None
    should_halt, reason = evaluate(work_id, store)
    if not should_halt:
        return None
    store.set_work_status(work_id, "halted", halted_reason=reason)
    return reason
