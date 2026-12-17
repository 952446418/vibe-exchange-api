"""主站真实票据（生产路径）预演。

`test_identity.py` 覆盖的是 `mock:` 票——联调用。真正上线后主站云函数发的是
`v1.<b64url(payload)>.<b64url(hmac)>`，用两边共享的 `VIBE_SSO_SECRET` 签。
这条路径**若不在这里跑通，等主站 PR 合了才发现字段名对不上，就只能现场改代码**。

这里按主站的签法自己造票（等价于对方云函数做的事），把契约钉在测试里：
- payload 取 `sub` 当主站 id、`nick` 当昵称、`avatar` 可选
- 签名是对 payload 段做 HMAC-SHA256，base64url 去掉 `=`
- 票过期、密钥不对、缺 sub 一律 401，不能降级成匿名
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import pytest

from tests.conftest import API

SHARED = "shared-with-master-site-2026"


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def ticket(
    sub: str = "lg-7788",
    *,
    nick: str | None = "林小列",
    avatar: str | None = None,
    secret: str = SHARED,
    ttl: int = 600,
    include_sub: bool = True,
) -> str:
    """模拟主站云函数 `activityTicket` 签一张票。"""
    now_ts = int(time.time())
    payload: dict[str, object] = {"iat": now_ts, "exp": now_ts + ttl, "ver": 1}
    if include_sub:
        payload["sub"] = sub
    if nick is not None:
        payload["nick"] = nick
    if avatar:
        payload["avatar"] = avatar
    body = b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    sig = b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"v1.{body}.{sig}"


def sso(client, value: str, device: str = "dev-master") -> dict:
    response = client.post(
        f"{API}/auth/sso",
        json={"ticket": value},
        headers={"X-Device-Id": device},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.fixture(autouse=True)
def shared_secret(monkeypatch):
    monkeypatch.setenv("VIBE_SSO_SECRET", SHARED)
    # 生产里 mock 票是关的，这里也关掉，确保走的真是签名票
    monkeypatch.setenv("VIBE_SSO_MOCK", "0")


def test_signed_ticket_opens_account_with_nickname(client) -> None:
    data = sso(client, ticket("lg-7788", nick="林小列"))
    assert data["token"].startswith("v1.")
    assert data["nickname"] == "林小列"

    me = client.get(f"{API}/me", headers={"Authorization": f"Bearer {data['token']}"})
    assert me.status_code == 200
    assert me.json()["data"]["source"] == "sso"


def test_same_master_id_is_same_account(client) -> None:
    first = sso(client, ticket("lg-7789", nick="阿列"), device="device-a")
    second = sso(client, ticket("lg-7789", nick="阿列改了名"), device="device-b")
    assert first["userId"] == second["userId"]


def test_avatar_from_ticket_is_stored(client) -> None:
    data = sso(client, ticket("lg-7790", avatar="https://linkgen.cc/a.png"))
    me = client.get(f"{API}/me", headers={"Authorization": f"Bearer {data['token']}"}).json()["data"]
    assert me["avatarUrl"] == "https://linkgen.cc/a.png"


def test_merge_do_not_double_initial_notes(client) -> None:
    """活动内先注册、再绑主站号：合并后额度仍是 300，不能翻成 600。"""
    reg = client.post(
        f"{API}/auth/register",
        json={"nickname": "先来的自己", "deviceId": "device-merge"},
        headers={"X-Device-Id": "device-merge"},
    ).json()["data"]
    header = {"Authorization": f"Bearer {reg['token']}"}
    bind = client.post(
        f"{API}/auth/bind",
        json={"ticket": ticket("lg-7791")},
        headers=header,
    )
    assert bind.status_code == 200, bind.text
    wallet = client.get(f"{API}/wallet", headers=header).json()["data"]
    assert wallet["balance"] == 300


def test_bad_signature_rejected(client) -> None:
    forged = ticket("lg-7792", secret="guess-wrong")
    response = client.post(f"{API}/auth/sso", json={"ticket": forged})
    assert response.status_code == 401


def test_expired_ticket_rejected(client) -> None:
    response = client.post(f"{API}/auth/sso", json={"ticket": ticket("lg-7793", ttl=-30)})
    assert response.status_code == 401


def test_ticket_without_sub_rejected(client) -> None:
    response = client.post(f"{API}/auth/sso", json={"ticket": ticket(include_sub=False)})
    assert response.status_code == 422 or response.status_code == 401


def test_no_shared_secret_means_closed(client, monkeypatch) -> None:
    """我们侧还没填 VIBE_SSO_SECRET 时，签名票必须报「未配置」而不是当成有效。"""
    monkeypatch.delenv("VIBE_SSO_SECRET", raising=False)
    response = client.post(f"{API}/auth/sso", json={"ticket": ticket("lg-7794")})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "SSO_NOT_CONFIGURED"
