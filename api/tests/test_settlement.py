"""结算口径单测：权重、子池、总账必须对得上。"""

from __future__ import annotations

from app.domain.settlement import (
    CREATOR_WEIGHTS,
    HoldingRow,
    RankedWork,
    SettlementInput,
    compute_settlement,
    split_amount,
)


def sample_input() -> SettlementInput:
    return SettlementInput(
        works=[
            RankedWork("w-1", 500),
            RankedWork("w-2", 400),
            RankedWork("w-3", 300),
            RankedWork("w-4", 200),
            RankedWork("w-5", 100),
        ],
        holdings=[
            HoldingRow("u1", "w-1", 300),
            HoldingRow("u2", "w-1", 100),
        ],
    )


def test_creator_weights_are_percent_of_total_pool() -> None:
    assert list(CREATOR_WEIGHTS) == [0.25, 0.15, 0.12, 0.10, 0.08]
    assert sum(CREATOR_WEIGHTS) == 0.70

    result = compute_settlement(sample_input())
    assert result.creatorTotal == 0.7
    assert [c.rank for c in result.creators] == [1, 2, 3, 4, 5]
    assert [c.share for c in result.creators] == [0.25, 0.15, 0.12, 0.10, 0.08]


def test_investor_subpool_split_by_vote_share() -> None:
    result = compute_settlement(sample_input())
    # 只有 w-1 有人持有：子池 = 0.3 × 0.4 = 0.12，按 300:100 拆
    by_account = {a.accountId: a for a in result.investors}
    assert round(by_account["u1"].share, 6) == 0.09
    assert round(by_account["u2"].share, 6) == 0.03
    assert round(result.investorTotal, 6) == 0.12


def test_only_top_five_share_the_pool() -> None:
    payload = SettlementInput(
        works=[RankedWork(f"w-{i}", 1000 - i * 10) for i in range(1, 8)],
        holdings=[],
    )
    result = compute_settlement(payload)
    assert len(result.ranked) == 5
    assert result.ranked[-1].workId == "w-5"
    assert result.creatorTotal == 0.7


def test_zero_vote_works_are_ignored() -> None:
    payload = SettlementInput(
        works=[RankedWork("w-1", 100), RankedWork("w-2", 0), RankedWork("w-3", 50)],
        holdings=[],
    )
    result = compute_settlement(payload)
    assert [row.workId for row in result.ranked] == ["w-1", "w-3"]
    # 只有两件有效作品：第 3–5 名的份额不发放，按合作方口径另行处理
    assert round(result.creatorTotal, 6) == 0.4


def test_tie_break_is_stable_by_work_id() -> None:
    payload = SettlementInput(
        works=[RankedWork("w-b", 100), RankedWork("w-a", 100)],
        holdings=[],
    )
    result = compute_settlement(payload)
    assert [row.workId for row in result.ranked] == ["w-a", "w-b"]


def test_split_amount_keeps_two_decimals() -> None:
    assert split_amount(0.25, 10000) == 2500.0
    assert split_amount(0.123456, 10000) == 1234.56
