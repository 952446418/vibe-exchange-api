"""注资单事务 + 登录身份模式后台可配。

守的几条线：
1. 扣款与写票要么全成、要么全滚：唯一约束撞车（并发重复提交）时余额必须原样退回
2. 余额不足时一笔账都不许动（不写流水、不加持仓）
3. 身份模式默认跟随环境变量；后台覆盖后立即生效、能回落到环境变量
4. 身份模式只有超管能改；主站密钥没配时不许切到「只认主站」，否则全员登不进来
"""

from __future__ import annotations

import os

import pytest

from app.domain import identity as identity_domain
from app.errors import ApiError
from app.store import store
from tests.conftest import API

SECRET = os.environ.get("VIBE_ADMIN_SECRET", "test-admin-secret")
OWNER = {"email": "owner-id@vibe.test", "name": "李梨", "password": "OwnerPass123", "role": "owner"}
OPS = {"email": "ops-id@vibe.test", "name": "运营小王", "password": "OpsPass1234", "role": "ops"}


def _owner(client) -> dict[str, str]:
    res = client.post(f"{API}/admin/session", json={"secret": SECRET, "name": "李梨"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['token']}"}


def _ops(client) -> dict[str, str]:
    header = _owner(client)
    assert client.post(f"{API}/admin/accounts", json=OPS, headers=header).status_code == 201
    res = client.post(f"{API}/admin/login", json={"email": OPS["email"], "password": OPS["password"]})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['token']}"}


def _account(uid: str, balance: int) -> None:
    record = store.account(uid, None)
    store.add_balance(uid, balance - record.balance)


# —— 注资单事务 ——


def test_invest_atomic_deducts_and_records_together() -> None:
    _account("tx-1", 300)
    booked = store.invest_atomic(
        account_id="tx-1",
        work_id="w-tx",
        amount=200,
        comment="看好这个方向的落地节奏",
        memo="投资 007 测试作品",
    )
    assert booked is not None
    balance, record = booked
    assert balance == 100
    assert record.amount == 200
    assert store.holding("tx-1", "w-tx") == 200
    assert any(row.delta == -200 for row in _ledger("tx-1"))


def test_invest_atomic_insufficient_leaves_nothing() -> None:
    _account("tx-2", 100)
    assert (
        store.invest_atomic(
            account_id="tx-2",
            work_id="w-tx2",
            amount=200,
            comment="余额不够的一笔",
        )
        is None
    )
    assert store.account("tx-2").balance == 100
    assert store.holding("tx-2", "w-tx2") == 0
    assert not any(row.kind == "vote" for row in _ledger("tx-2"))


def test_invest_atomic_rolls_back_on_duplicate_key() -> None:
    """同一幂等键写第二次会撞唯一约束：整笔回滚，余额不能被扣掉一半。"""
    _account("tx-3", 500)
    first = store.invest_atomic(
        account_id="tx-3",
        work_id="w-tx3",
        amount=100,
        comment="第一次提交",
        idempotency_key="dup-key-1",
    )
    assert first is not None
    assert store.account("tx-3").balance == 400

    with pytest.raises(ApiError) as caught:
        store.invest_atomic(
            account_id="tx-3",
            work_id="w-tx3",
            amount=100,
            comment="并发重放",
            idempotency_key="dup-key-1",
        )
    assert caught.value.status == 409
    # 关键断言：钱没动、持仓没变，只有第一笔
    assert store.account("tx-3").balance == 400
    assert store.holding("tx-3", "w-tx3") == 100
    assert len([row for row in _ledger("tx-3") if row.kind == "vote"]) == 1


def _ledger(uid: str):
    return store.list_ledger(uid, limit=50)


# —— 身份模式 ——


def test_identity_defaults_to_env(client) -> None:
    data = client.get(f"{API}/admin/identity", headers=_owner(client)).json()["data"]
    assert data["mode"] in {"both", "local", "sso"}
    assert data["overridden"] is False
    assert data["envDefault"] == data["mode"]


def test_identity_owner_can_switch_and_reset(client) -> None:
    header = _owner(client)
    res = client.patch(f"{API}/admin/identity", headers=header, json={"mode": "local"})
    assert res.status_code == 200, res.text
    assert res.json()["data"]["mode"] == "local"
    assert identity_domain.current() == "local"

    res = client.patch(f"{API}/admin/identity", headers=header, json={"reset": True})
    assert res.status_code == 200, res.text
    assert res.json()["data"]["overridden"] is False


def test_identity_mode_only_owner(client) -> None:
    res = client.patch(f"{API}/admin/identity", headers=_ops(client), json={"mode": "local"})
    assert res.status_code == 403, res.text


def test_identity_sso_blocked_without_secret(client, monkeypatch) -> None:
    monkeypatch.delenv("VIBE_SSO_SECRET", raising=False)
    monkeypatch.setenv("VIBE_SSO_MOCK", "0")
    res = client.patch(f"{API}/admin/identity", headers=_owner(client), json={"mode": "sso"})
    assert res.status_code == 400, res.text
    assert "VIBE_SSO_SECRET" in res.json()["error"]["message"]
