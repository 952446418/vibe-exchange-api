"""自建账号体系：邮箱 + 密码。

守的底线：
1. 同一个邮箱只能注册一次（大小写不敏感），重复注册回 EMAIL_TAKEN
2. 密码错、邮箱不存在，对外都是同一句话「邮箱或密码不对」，不给枚举空间
3. 游客号（一键进入）可以补邮箱密码升格，uid 不变、余额不变
4. 密码落库是 scrypt 密文，明文不出现在任何存储里
5. 邮箱/密码格式不合规在入口就挡掉
"""

from __future__ import annotations

from app.security import password as pwd
from app.store import store
from tests.conftest import API


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_email(client, email: str, password: str, nickname: str = "邮箱用户"):
    return client.post(
        f"{API}/auth/register",
        json={"email": email, "password": password, "nickname": nickname},
        headers={"X-Device-Id": f"dev-{email}"},
    )


def login(client, email: str, password: str):
    return client.post(
        f"{API}/auth/login",
        json={"email": email, "password": password},
        headers={"X-Device-Id": "dev-login"},
    )


def test_register_and_login_with_password(client):
    r = register_email(client, "Alice@Example.com", "vibe2026abc")
    assert r.status_code == 200, r.text
    session = r.json()["data"]
    assert session["balance"] == 300
    assert session["token"]

    # 大小写不敏感
    r2 = login(client, "alice@example.com", "vibe2026abc")
    assert r2.status_code == 200, r2.text
    assert r2.json()["data"]["userId"] == session["userId"]


def test_duplicate_email_rejected(client):
    assert register_email(client, "dup@example.com", "vibe2026abc").status_code == 200
    r = register_email(client, "DUP@example.com", "another2026")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "EMAIL_TAKEN"


def test_wrong_password_and_unknown_email_look_the_same(client):
    assert register_email(client, "bob@example.com", "vibe2026abc").status_code == 200
    wrong = login(client, "bob@example.com", "notthepassword1")
    unknown = login(client, "nobody@example.com", "whatever2026")
    assert wrong.status_code == 400 and unknown.status_code == 400
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_password_is_hashed_not_plain(client):
    r = register_email(client, "hash@example.com", "vibe2026abc")
    uid = r.json()["data"]["userId"]
    stored = store.password_hash(uid)
    assert stored and stored.startswith("scrypt$")
    assert "vibe2026abc" not in stored
    assert pwd.verify_password("vibe2026abc", stored)
    assert not pwd.verify_password("vibe2026abd", stored)


def test_weak_password_and_bad_email_rejected(client):
    assert register_email(client, "weak@example.com", "12345678").status_code == 400
    assert register_email(client, "short@example.com", "a1").status_code == 400
    assert register_email(client, "not-an-email", "vibe2026abc").status_code == 400


def test_guest_account_can_upgrade_credentials(client):
    guest = client.post(
        f"{API}/auth/register",
        json={"nickname": "游客号"},
        headers={"X-Device-Id": "dev-guest-up"},
    )
    assert guest.status_code == 200, guest.text
    session = guest.json()["data"]
    token = session["token"]

    before = client.get(f"{API}/auth/credentials", headers=bearer(token))
    assert before.json()["data"]["hasPassword"] is False

    r = client.post(
        f"{API}/auth/credentials",
        json={"email": "guest@example.com", "password": "vibe2026abc"},
        headers={**bearer(token), "X-Device-Id": "dev-guest-up"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["email"] == "guest@example.com"

    # uid 和余额都不变，只是多了密码
    after = login(client, "guest@example.com", "vibe2026abc")
    assert after.status_code == 200
    assert after.json()["data"]["userId"] == session["userId"]
    assert after.json()["data"]["balance"] == 300


def test_credentials_email_conflict(client):
    assert register_email(client, "taken@example.com", "vibe2026abc").status_code == 200
    guest = client.post(
        f"{API}/auth/register",
        json={"nickname": "抢邮箱"},
        headers={"X-Device-Id": "dev-guest-2"},
    ).json()["data"]
    r = client.post(
        f"{API}/auth/credentials",
        json={"email": "taken@example.com", "password": "vibe2026abc"},
        headers={**bearer(guest["token"]), "X-Device-Id": "dev-guest-2"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "EMAIL_TAKEN"


def test_login_requires_password_set(client):
    guest = client.post(
        f"{API}/auth/register",
        json={"nickname": "没密码"},
        headers={"X-Device-Id": "dev-nopw"},
    ).json()["data"]
    r = login(client, "nopw@example.com", "vibe2026abc")
    assert r.status_code == 400
    assert "邮箱或密码不对" in r.json()["error"]["message"]
    assert guest["userId"]
