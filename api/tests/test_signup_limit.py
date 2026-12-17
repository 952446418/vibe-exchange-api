"""开号限流：别让脚本批量开号薅初始票。

守的底线：
1. 同一设备连着注册多个邮箱号，超过额度就 429
2. 同一 IP 换设备继续刷，也会被拦住
3. 同一个 /24 网段换 IP 继续刷，还有一层网段额度
4. 游客一键进入同样受管，不然绕开邮箱限制就能白拿 300 票
5. 额度可用环境变量调，开投当天要放宽不用改代码
"""

from __future__ import annotations

import pytest

from app.domain import limits as limits_domain
from app.store import store
from tests.conftest import API


@pytest.fixture(autouse=True)
def fresh_limits():
    """额度有 10 秒进程缓存，用例里改环境变量后必须让它重新读。"""
    limits_domain.invalidate()
    yield
    limits_domain.invalidate()


def register(client, email: str, device: str, ip: str = "10.0.0.7"):
    return client.post(
        f"{API}/auth/register",
        json={"email": email, "password": "vibe2026abc", "nickname": "限流测试"},
        headers={"X-Device-Id": device, "X-Forwarded-For": ip},
    )


def guest(client, device: str, ip: str = "10.0.0.7"):
    return client.post(
        f"{API}/auth/session",
        json={},
        headers={"X-Device-Id": device, "X-Forwarded-For": ip},
    )


def test_same_device_cannot_register_many(client):
    for i in range(3):
        assert register(client, f"dev{i}@example.com", "same-device").status_code == 200
    blocked = register(client, "dev3@example.com", "same-device")
    assert blocked.status_code == 429, blocked.text
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert blocked.headers.get("Retry-After")


def test_same_ip_with_new_devices_hits_ip_cap(client, monkeypatch):
    monkeypatch.setenv("VIBE_SIGNUP_EMAIL_IP", "2")
    monkeypatch.setenv("VIBE_SIGNUP_EMAIL_DEVICE", "9")
    assert register(client, "ip0@example.com", "d0", ip="10.0.5.1").status_code == 200
    assert register(client, "ip1@example.com", "d1", ip="10.0.5.1").status_code == 200
    blocked = register(client, "ip2@example.com", "d2", ip="10.0.5.1")
    assert blocked.status_code == 429


def test_same_subnet_with_rotating_ip_hits_net_cap(client, monkeypatch):
    """换 IP 但还在同一个 /24：前面 ip 额度放宽，也要被网段额度挡住。"""
    monkeypatch.setenv("VIBE_SIGNUP_EMAIL_IP", "9")
    monkeypatch.setenv("VIBE_SIGNUP_EMAIL_NET", "2")
    monkeypatch.setenv("VIBE_SIGNUP_EMAIL_DEVICE", "9")
    assert register(client, "net0@example.com", "n0", ip="10.0.9.11").status_code == 200
    assert register(client, "net1@example.com", "n1", ip="10.0.9.12").status_code == 200
    blocked = register(client, "net2@example.com", "n2", ip="10.0.9.13")
    assert blocked.status_code == 429


def test_guest_entry_is_limited_too(client, monkeypatch):
    """游客一键进入也发 300 票，额度必须单独管住。"""
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_IP", "2")
    assert guest(client, "g0").status_code == 200
    assert guest(client, "g1").status_code == 200
    blocked = guest(client, "g2")
    assert blocked.status_code == 429


def test_blocked_attempt_leaves_no_account(client):
    for i in range(3):
        register(client, f"clean{i}@example.com", "clean-device")
    before = len(store.accounts_on_device("clean-device"))
    assert register(client, "clean9@example.com", "clean-device").status_code == 429
    assert len(store.accounts_on_device("clean-device")) == before


def test_existing_account_login_not_blocked_by_signup_limits(client):
    """额度只管开号，已经在用的号照样能登录。"""
    for i in range(3):
        register(client, f"keep{i}@example.com", "keep-device")
    assert register(client, "keep9@example.com", "keep-device").status_code == 429
    ok = client.post(
        f"{API}/auth/login",
        json={"email": "keep0@example.com", "password": "vibe2026abc"},
        headers={"X-Device-Id": "other-device"},
    )
    assert ok.status_code == 200, ok.text


def test_limit_can_be_widened_by_env(client, monkeypatch):
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_IP", "5")
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_DEVICE", "5")
    for i in range(5):
        assert guest(client, f"wide{i}", ip="10.1.0.5").status_code == 200
    assert guest(client, "wide9", ip="10.1.0.5").status_code == 429


def test_spoofed_forwarded_header_cannot_reset_quota(client, monkeypatch):
    """客户端自己在 XFF 前面塞假 IP 不管用：只认最后一跳（我们 nginx 写的那段）。"""
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_IP", "2")
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_DEVICE", "9")
    for i, fake in enumerate(["1.1.1.1", "2.2.2.2"]):
        r = client.post(
            f"{API}/auth/session",
            json={},
            headers={"X-Device-Id": f"spoof{i}", "X-Forwarded-For": f"{fake}, 10.0.7.7"},
        )
        assert r.status_code == 200, r.text
    blocked = client.post(
        f"{API}/auth/session",
        json={},
        headers={"X-Device-Id": "spoof3", "X-Forwarded-For": "3.3.3.3, 10.0.7.7"},
    )
    assert blocked.status_code == 429


def test_real_ip_header_wins_over_forwarded(client, monkeypatch):
    """X-Real-IP 是 nginx 覆盖写的，比 XFF 可信，优先用它。"""
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_IP", "2")
    monkeypatch.setenv("VIBE_SIGNUP_GUEST_DEVICE", "9")
    for i in range(2):
        r = client.post(
            f"{API}/auth/session",
            json={},
            headers={
                "X-Device-Id": f"real{i}",
                "X-Real-IP": "10.0.8.8",
                "X-Forwarded-For": f"9.9.9.{i}",
            },
        )
        assert r.status_code == 200, r.text
    blocked = client.post(
        f"{API}/auth/session",
        json={},
        headers={"X-Device-Id": "real9", "X-Real-IP": "10.0.8.8", "X-Forwarded-For": "9.9.9.9"},
    )
    assert blocked.status_code == 429
