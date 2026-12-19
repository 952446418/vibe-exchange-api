"""规则页文案：对外只读，后台可写。

放在单独 router 是为了让公开面尽量窄——规则页只需要读一个接口，
不牵扯账户、投票、后台权限。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.deps import API_PREFIX, ERROR_RESPONSES, require_event
from app.domain import rulecopy
from app.schemas import Envelope, RulesCopy, RulesPair, RulesTimelineItem

router = APIRouter(
    prefix=API_PREFIX,
    tags=["规则"],
    dependencies=[Depends(require_event)],
    responses=ERROR_RESPONSES,
)


def to_schema(copy: dict[str, object]) -> RulesCopy:
    return RulesCopy(
        lead=str(copy["lead"]),
        note=str(copy["note"]),
        timeline=[RulesTimelineItem(**row) for row in copy["timeline"]],  # type: ignore[arg-type]
        voting=[RulesPair(**row) for row in copy["voting"]],  # type: ignore[arg-type]
        fairPlay=[RulesPair(**row) for row in copy["fairPlay"]],  # type: ignore[arg-type]
        tokendance=[RulesPair(**row) for row in copy["tokendance"]],  # type: ignore[arg-type]
        settlement=[str(row) for row in copy["settlement"]],  # type: ignore[union-attr]
        privacy=[str(row) for row in copy["privacy"]],  # type: ignore[union-attr]
        overridden=rulecopy.overridden(),
        defaults=rulecopy.defaults(),
    )


@router.get(
    "/rules/content",
    response_model=Envelope[RulesCopy],
    summary="规则页文案（活动期间可能被运营改过）",
)
def read_rules_copy() -> Envelope[RulesCopy]:
    return Envelope(data=to_schema(rulecopy.current()))
