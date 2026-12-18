"""资金写入的原子性。

守的几条线：
1. 余额扣减是「条件扣」：余额不够就扣不动，不能先读后写，否则双击/重试会造票
2. 改投撤出同样要条件扣：并发改投不能把同一份持仓退两遍
3. 持仓加成要交给数据库做加法，读改写会丢一笔
4. 分享凭证只能核销一次：两个并发请求不能领两份奖励
5. 改密码后，改之前的令牌必须立刻失效（令牌无状态，不校验这条就拦不住）
"""

from __future__ import annotations

import pytest

from app.store import store
from tests.conftest import API

EMAIL = "atomic@vibe.local"
PASSWORD = "vibe2026abc"


def _account(uid: str, balance: int) -> None:
    record = store.account(uid, None)
    store.add_balance(uid, balance - record.balance)


def test_try_spend_never_overdraws():
    _account("spend-1", 300)
    assert store.try_spend("spend-1", 200) == 100
    # 第二次扣 200：余额只剩 100，必须扣不动（旧写法会把它压到 0 并照记一笔）
    assert store.try_spend("spend-1", 200) is None
    assert store.account("spend-1").balance == 100


def test_try_spend_rejects_non_positive():
    _account("spend-2", 100)
    assert store.try_spend("spend-2", 0) is None
    assert store.try_spend("spend-2", -50) is None
    assert store.account("spend-2").balance == 100


def test_try_take_holding_is_conditional():
    _account("hold-1", 300)
    store.add_holding("hold-1", "w-1", 200)
    assert store.try_take_holding("hold-1", "w-1", 200) is True
    # 同一份持仓不能撤第二次
    assert store.try_take_holding("hold-1", "w-1", 200) is False
    assert store.holding("hold-1", "w-1") == 0


def test_add_holding_accumulates():
    _account("hold-2", 300)
    store.add_holding("hold-2", "w-2", 100)
    store.add_holding("hold-2", "w-2", 100)
    assert store.holding("hold-2", "w-2") == 200
    store.add_holding("hold-2", "w-2", -200)
    assert store.holding("hold-2", "w-2") == 0


def test_share_intent_redeems_once():
    _account("share-1", 300)
    intent = store.create_share_intent(account_id="share-1", ttl_seconds=3600)
    assert store.redeem_share_intent(intent.intentId, "share-1") is not None
    assert store.redeem_share_intent(intent.intentId, "share-1") is None


def test_password_reset_revokes_old_session(client):
    resp = client.post(
        f"{API}/auth/register",
        json={"email": EMAIL, "password": PASSWORD, "nickname": "改密的人"},
        headers={"X-Device-Id": "dev-atomic", "X-Forwarded-For": "10.20.0.1"},
    )
    assert resp.status_code == 200, resp.text
    old_token = resp.json()["data"]["token"]

    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # 直接换掉密码（等价于走完找回密码），旧令牌必须立刻不认
    from app.security import password as pwd

    store.set_password(resp.json()["data"]["userId"], pwd.hash_password("vibe2027xyz"))
    after = client.get(f"{API}/me", headers={"Authorization": f"Bearer {old_token}"})
    assert after.status_code == 401
    assert after.json()["error"]["code"] == "NEED_LOGIN"


def test_reset_endpoint_revokes_previous_session(client, monkeypatch):
    """完整走一遍找回密码：重置前拿到的令牌在重置后失效，重置返回的新令牌可用。"""
    from app import mailer

    codes: list[str] = []

    def fake_send(to: str, code: str, ttl_minutes: int) -> str:
        codes.append(code)
        return "test-id"

    monkeypatch.setattr(mailer, "send_reset_code", fake_send)

    first = client.post(
        f"{API}/auth/register",
        json={"email": "revoke@vibe.local", "password": PASSWORD, "nickname": "被顶掉的人"},
        headers={"X-Device-Id": "dev-revoke", "X-Forwarded-For": "10.20.0.2"},
    )
    assert first.status_code == 200, first.text
    old_token = first.json()["data"]["token"]

    assert (
        client.post(
            f"{API}/auth/password/forgot",
            json={"email": "revoke@vibe.local"},
            headers={"X-Forwarded-For": "10.20.0.3"},
        ).status_code
        == 200
    )
    assert codes, "没有截到验证码"

    reset = client.post(
        f"{API}/auth/password/reset",
        json={"email": "revoke@vibe.local", "code": codes[-1], "password": "vibe2027xyz"},
        headers={"X-Forwarded-For": "10.20.0.3"},
    )
    assert reset.status_code == 200, reset.text

    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401
    new_token = reset.json()["data"]["token"]
    assert client.get(f"{API}/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200


@pytest.mark.parametrize("amount", [400])
def test_invest_rejects_insufficient_balance(client, amount):
    """注册领 3 张（300），想投 400：业务校验先拦（不是靠扣成负数兜底）。"""
    resp = client.post(
        f"{API}/auth/register",
        json={"email": "poor@vibe.local", "password": PASSWORD, "nickname": "余额不够"},
        headers={"X-Device-Id": "dev-poor", "X-Forwarded-For": "10.20.0.4"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["data"]["token"]
    works = client.get(f"{API}/works", params={"status": "listed"}).json()["data"]["items"]
    target = next(w for w in works if w["authorId"] != resp.json()["data"]["userId"])
    out = client.post(
        f"{API}/works/{target['workId']}/investments",
        json={"amount": amount, "comment": "这段评语只是为了通过最小长度校验"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert out.status_code == 400, out.text
