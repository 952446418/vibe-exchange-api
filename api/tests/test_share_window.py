"""分享发钞的时间窗：只在投票期放行。

开盘前若能让分享生效，用户在 12/17 注册就能每天攒 3 张，到 12/21 开盘
比后来者多十几张票——等于用时间差抢跑。锁仓后更不能加票。
"""

from __future__ import annotations

import pytest

from app.domain.clock import set_clock

from .conftest import API, auth

BEFORE_OPEN = "2026-12-18T10:00:00+08:00"
LOCKED = "2026-12-29T10:00:00+08:00"


@pytest.mark.parametrize("moment", [BEFORE_OPEN, LOCKED])
def test_share_intent_blocked_outside_voting(client, moment: str) -> None:
    set_clock(moment)
    response = client.post(f"{API}/share/intents", headers=auth("u-window-1"))
    assert response.status_code == 409, response.text
    code = response.json()["error"]["code"]
    assert code == ("EVENT_NOT_OPEN" if moment == BEFORE_OPEN else "EVENT_CLOSED")


def test_share_claim_blocked_before_open(client) -> None:
    set_clock("2026-12-22T10:00:00+08:00")
    intent = client.post(f"{API}/share/intents", headers=auth("u-window-2"))
    assert intent.status_code == 200, intent.text
    share_id = intent.json()["data"]["shareId"]

    # 同一张凭证，过了开盘时间也不能在开盘前核销
    set_clock(BEFORE_OPEN)
    claim = client.post(
        f"{API}/share/claims",
        headers=auth("u-window-2"),
        json={"shareId": share_id},
    )
    assert claim.status_code == 409, claim.text
    assert claim.json()["error"]["code"] == "EVENT_NOT_OPEN"


def test_share_claim_blocked_after_lock(client) -> None:
    set_clock("2026-12-22T10:00:00+08:00")
    intent = client.post(f"{API}/share/intents", headers=auth("u-window-3"))
    share_id = intent.json()["data"]["shareId"]

    set_clock(LOCKED)
    claim = client.post(
        f"{API}/share/claims",
        headers=auth("u-window-3"),
        json={"shareId": share_id},
    )
    assert claim.status_code == 409, claim.text
    assert claim.json()["error"]["code"] == "EVENT_CLOSED"
