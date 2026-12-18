"""登录防爆破：换 IP 也绕不过「同一邮箱」这层。

为什么单独立一条：只按 IP 限流的话，用代理池对某个邮箱慢慢试密码是拦不住的。
底线：
1. 同一邮箱连续错密码，10 次内必 429
2. 每次都换源 IP，仍然 429（说明键在邮箱上，不在 IP 上）
3. 正常登录不受影响（额度内）
"""

from __future__ import annotations

import pytest

from app.domain import limits as limits_domain
from tests.conftest import API


@pytest.fixture(autouse=True)
def fresh_limits():
    limits_domain.invalidate()
    yield
    limits_domain.invalidate()


def register(client, email: str = "target@vibe.local", device: str = "login-limit-dev"):
    resp = client.post(
        f"{API}/auth/register",
        json={"email": email, "password": "vibe2026abc", "nickname": "被爆破"},
        headers={"X-Device-Id": device, "X-Forwarded-For": "10.9.0.1"},
    )
    assert resp.status_code == 200, resp.text


def login(client, password: str, ip: str):
    return client.post(
        f"{API}/auth/login",
        json={"email": "target@vibe.local", "password": password},
        headers={"X-Forwarded-For": ip},
    )


def test_wrong_password_is_capped_per_email_even_across_ips(client):
    register(client)
    codes = [login(client, f"wrong-{i}", f"198.51.100.{i + 1}").status_code for i in range(12)]
    assert codes[0] == 400
    assert 429 in codes, codes
    assert codes.index(429) <= 10, codes


def test_correct_password_within_budget_still_works(client):
    register(client)
    resp = login(client, "vibe2026abc", "198.51.100.200")
    assert resp.status_code == 200, resp.text
