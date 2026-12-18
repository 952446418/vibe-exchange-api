"""找回密码：验证码发信 + 换密码。

守的几条线：
1. 邮箱没注册过也回「发出去了」——不然这就是个账号枚举接口
2. 验证码只能用一个、15 分钟过期、错 5 次就作废
3. 同一邮箱每小时最多要 5 次码，防止拿别人邮箱刷信烧额度
4. 重置成功后新旧密码的登录结果必须反过来
"""

from __future__ import annotations

import pytest

from app import mailer
from app.domain import limits as limits_domain
from tests.conftest import API, auth

EMAIL = "reset@vibe.local"
PASSWORD = "vibe2026abc"
NEW_PASSWORD = "vibe2027xyz"


@pytest.fixture(autouse=True)
def fresh_limits():
    limits_domain.invalidate()
    yield
    limits_domain.invalidate()


@pytest.fixture
def mailbox(monkeypatch):
    """把发信截下来，记录收到的明文码。"""
    sent: list[dict] = []

    def fake_send(to: str, code: str, ttl_minutes: int) -> str:
        sent.append({"to": to, "code": code, "ttl": ttl_minutes})
        return "test-message-id"

    monkeypatch.setattr(mailer, "send_reset_code", fake_send)
    return sent


def _register(client, email: str = EMAIL, password: str = PASSWORD) -> None:
    resp = client.post(
        f"{API}/auth/register",
        json={"email": email, "password": password, "nickname": "改密的人"},
        headers={"X-Device-Id": f"dev-{email}", "X-Forwarded-For": "10.10.0.1"},
    )
    assert resp.status_code == 200, resp.text


def _forgot(client, email: str = EMAIL, ip: str = "10.10.0.9"):
    return client.post(
        f"{API}/auth/password/forgot",
        json={"email": email},
        headers={"X-Forwarded-For": ip},
    )


def _reset(client, code: str, password: str = NEW_PASSWORD, email: str = EMAIL):
    return client.post(
        f"{API}/auth/password/reset",
        json={"email": email, "code": code, "password": password},
        headers={"X-Forwarded-For": "10.10.0.9"},
    )


def test_reset_flow_changes_password(client, mailbox):
    _register(client)
    resp = _forgot(client)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["sent"] is True
    assert len(mailbox) == 1 and mailbox[0]["to"] == EMAIL
    assert mailbox[0]["ttl"] == 15
    code = mailbox[0]["code"]
    assert len(code) == 6 and code.isdigit()

    done = _reset(client, code)
    assert done.status_code == 200, done.text
    assert done.json()["data"]["userId"]

    old = client.post(f"{API}/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert old.status_code == 400
    new = client.post(f"{API}/auth/login", json={"email": EMAIL, "password": NEW_PASSWORD})
    assert new.status_code == 200, new.text


def test_unknown_email_looks_the_same_and_sends_nothing(client, mailbox):
    resp = _forgot(client, "nobody@vibe.local")
    assert resp.status_code == 200
    assert resp.json()["data"]["sent"] is True
    assert mailbox == []


def test_code_is_single_use(client, mailbox):
    _register(client)
    _forgot(client)
    code = mailbox[0]["code"]
    assert _reset(client, code).status_code == 200
    again = _reset(client, code, password="vibe2028abc")
    assert again.status_code == 400
    assert again.json()["error"]["code"] == "INVALID_REQUEST" or again.json()["error"]["message"]


def test_wrong_code_is_capped_at_five_attempts(client, mailbox):
    _register(client)
    _forgot(client)
    code = mailbox[0]["code"]
    for _ in range(5):
        assert _reset(client, "000000").status_code == 400
    blocked = _reset(client, code)
    assert blocked.status_code == 400
    assert "次数太多" in blocked.json()["error"]["message"]


def test_code_expires(client, mailbox):
    from datetime import timedelta

    from app.domain.clock import now, set_clock

    _register(client)
    _forgot(client)
    code = mailbox[0]["code"]
    set_clock(now() + timedelta(minutes=16))
    expired = _reset(client, code)
    assert expired.status_code == 400
    assert "过期" in expired.json()["error"]["message"]


def test_same_email_is_rate_limited(client, mailbox):
    _register(client)
    codes = [_forgot(client, ip=f"10.10.1.{i + 1}").status_code for i in range(7)]
    assert 429 in codes, codes
    assert codes.index(429) <= 5, codes


def test_admin_mail_status_and_test_without_key(client, monkeypatch):
    monkeypatch.delenv("VIBE_RESEND_API_KEY", raising=False)
    monkeypatch.delenv("VIBE_MAIL_MOCK", raising=False)
    admin = auth("admin")

    status = client.get(f"{API}/admin/mail/status", headers=admin)
    assert status.status_code == 200, status.text
    assert status.json()["data"]["enabled"] is False
    assert "VIBE_RESEND_API_KEY" in status.json()["data"]["reason"]

    refused = client.post(f"{API}/admin/mail/test", headers=admin, json={"to": "ops@vibe.local"})
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "MAIL_NOT_CONFIGURED"


def test_admin_mail_test_sends_with_key(client, monkeypatch):
    monkeypatch.setenv("VIBE_RESEND_API_KEY", "re_test_key")
    called: list[str] = []
    monkeypatch.setattr(mailer, "send_test", lambda to: called.append(to) or "msg_1")

    resp = client.post(
        f"{API}/admin/mail/test", headers=auth("admin"), json={"to": "ops@vibe.local"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["messageId"] == "msg_1"
    assert called == ["ops@vibe.local"]
