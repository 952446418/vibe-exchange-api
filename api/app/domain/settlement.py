"""收盘结算口径（12.14 会议结论）。

    创作者池 = 总池 70%，Top1–5 权重 25 / 15 / 12 / 10 / 8 (%)
    投资人池 = 总池 30%，Top1–5 名次子池 40 / 30 / 15 / 10 / 5 (%)
    子池内按「个人对该作品的有效票数」占比分配

注意 25+15+12+10+8 = 70：这五个数本身就是占总奖金池的百分比，不要再乘 0.7。
奖金总额与发放方式还没定，所以本模块只输出比例，不出现金额。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.schemas import (
    CreatorAward,
    InvestorAward,
    InvestorHit,
    Settlement,
    SettlementRanked,
)

CREATOR_WEIGHTS: tuple[float, ...] = (0.25, 0.15, 0.12, 0.10, 0.08)
INVESTOR_WEIGHTS: tuple[float, ...] = (0.40, 0.30, 0.15, 0.10, 0.05)
CREATOR_POOL_SHARE = 0.7
INVESTOR_POOL_SHARE = 0.3


@dataclass(frozen=True, slots=True)
class RankedWork:
    workId: str
    votes: int


@dataclass(frozen=True, slots=True)
class HoldingRow:
    accountId: str
    workId: str
    amount: int


@dataclass(frozen=True, slots=True)
class SettlementInput:
    # 有效票数（已剔除异常票）
    works: list[RankedWork]
    holdings: list[HoldingRow]


def compute_settlement(payload: SettlementInput) -> Settlement:
    # 同分规则未定：暂按「票数降序、workId 升序」稳定排序，上线前需产品确认
    ordered = sorted(
        (w for w in payload.works if w.votes > 0),
        key=lambda w: (-w.votes, w.workId),
    )[:5]
    ranked = [
        SettlementRanked(rank=index + 1, workId=row.workId, votes=row.votes)
        for index, row in enumerate(ordered)
    ]

    creators = [
        CreatorAward(
            workId=row.workId,
            rank=index + 1,
            votes=row.votes,
            share=CREATOR_WEIGHTS[index] if index < len(CREATOR_WEIGHTS) else 0.0,
        )
        for index, row in enumerate(ordered)
    ]

    investors: dict[str, InvestorAward] = {}
    for index, row in enumerate(ordered):
        sub_pool = INVESTOR_POOL_SHARE * (
            INVESTOR_WEIGHTS[index] if index < len(INVESTOR_WEIGHTS) else 0.0
        )
        rows = [h for h in payload.holdings if h.workId == row.workId and h.amount > 0]
        total_amount = sum(h.amount for h in rows)
        if total_amount <= 0:
            continue
        for holding in rows:
            sub_share = holding.amount / total_amount
            current = investors.get(holding.accountId) or InvestorAward(
                accountId=holding.accountId, share=0.0, hits=[]
            )
            current.share = round6(current.share + sub_pool * sub_share)
            current.hits.append(
                InvestorHit(
                    rank=index + 1,
                    workId=row.workId,
                    amount=holding.amount,
                    subShare=round6(sub_share),
                )
            )
            investors[holding.accountId] = current

    ordered_investors = sorted(investors.values(), key=lambda a: -a.share)

    return Settlement(
        ranked=ranked,
        creators=creators,
        investors=ordered_investors,
        creatorTotal=round6(sum(c.share for c in creators)),
        investorTotal=round6(sum(i.share for i in ordered_investors)),
    )


def round6(value: float) -> float:
    return round(value * 1_000_000) / 1_000_000


def split_amount(share: float, total_pool: float) -> float:
    """奖金总额确定后，用比例换金额（单位元），保留 2 位。"""
    return round(share * total_pool * 100) / 100
