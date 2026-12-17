"""结算入参装配：把存储里的流水折成结算需要的形状。"""

from __future__ import annotations

from app.domain.settlement import HoldingRow, RankedWork, SettlementInput, compute_settlement
from app.schemas import Settlement
from app.store import store


def current_settlement() -> Settlement:
    return compute_settlement(
        SettlementInput(
            works=[
                RankedWork(workId=work.workId, votes=store.votes_for(work.workId))
                for work in store.list_works()
            ],
            holdings=[
                HoldingRow(accountId=account_id, workId=work_id, amount=amount)
                for (account_id, work_id), amount in store.holding_map().items()
            ],
        )
    )
