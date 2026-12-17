"""限流额度与规则页文案：后台可改、10 秒内生效、能回滚。

守的底线：
1. 额度默认值和代码里写死的一致，不改变上线前的实际行为
2. 越界/未知键拒绝，别让人一把改成 0 把站打死
3. 一键回滚回默认
4. 规则页文案是结构化纯文本，空时间线这种把页面搞瞎的提交要拒绝
5. 规则页对外可读，且默认文案不能再提主站统一登录（已改自建账号）
"""

from __future__ import annotations

from app.domain import limits as limits_domain
from app.domain import rulecopy
from tests.conftest import API, auth


def bearer() -> dict[str, str]:
    return auth("admin")


def test_limits_defaults_match_code(client):
    r = client.get(f"{API}/admin/limits", headers=bearer())
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["limits"]["invest"] == 20
    assert data["limits"]["signupGuestIp"] == 20
    assert data["windows"]["invest"] == 60
    assert data["windows"]["signupGuestIp"] == 3600
    assert data["overridden"] is False


def test_patch_and_null_and_reset(client):
    headers = bearer()
    r = client.patch(f"{API}/admin/limits", headers=headers, json={"limits": {"invest": 5}})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["limits"]["invest"] == 5
    assert limits_domain.get("invest") == 5

    r = client.patch(f"{API}/admin/limits", headers=headers, json={"limits": {"invest": None}})
    assert r.json()["data"]["limits"]["invest"] == 20

    client.patch(f"{API}/admin/limits", headers=headers, json={"limits": {"read": 999}})
    r = client.patch(f"{API}/admin/limits", headers=headers, json={"reset": True})
    data = r.json()["data"]
    assert data["overridden"] is False
    assert data["limits"]["read"] == 180


def test_limits_reject_bad_input(client):
    headers = bearer()
    assert client.patch(
        f"{API}/admin/limits", headers=headers, json={"limits": {"invest": 0}}
    ).status_code in (400, 422)
    assert client.patch(
        f"{API}/admin/limits", headers=headers, json={"limits": {"nope": 3}}
    ).status_code in (400, 422)


def test_admin_endpoints_need_token(client):
    assert client.get(f"{API}/admin/limits").status_code in (401, 403)
    assert client.patch(
        f"{API}/admin/rules-copy", json={"lead": "x"}
    ).status_code in (401, 403)


def test_rule_copy_public_and_self_built_login(client):
    r = client.get(f"{API}/rules/content")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["timeline"] and data["voting"] and data["fairPlay"]
    assert data["overridden"] is False
    assert "邮箱" in data["privacy"][0]


def test_rule_copy_edit_then_reset(client):
    headers = bearer()
    r = client.patch(
        f"{API}/admin/rules-copy",
        headers=headers,
        json={"lead": "改过的总纲", "settlement": ["只留一条结算说明"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["overridden"] is True

    public = client.get(f"{API}/rules/content").json()["data"]
    assert public["lead"] == "改过的总纲"
    assert public["settlement"] == ["只留一条结算说明"]

    client.patch(f"{API}/admin/rules-copy", headers=headers, json={"reset": True})
    again = client.get(f"{API}/rules/content").json()["data"]
    assert again["overridden"] is False
    assert again["lead"] != "改过的总纲"


def test_rule_copy_rejects_empty_timeline(client):
    r = client.patch(f"{API}/admin/rules-copy", headers=bearer(), json={"timeline": []})
    assert r.status_code in (400, 422)
    assert rulecopy.overridden() is False


def test_read_limit_override_actually_blocks():
    """额度调小后必须真的返回 429——顺带守住「429 不能被当成 Redis 故障降级」。"""
    from app.security import ratelimit as rl

    limits_domain.apply({"read": 10})
    try:
        for _ in range(10):
            rl.limiter.hit("read", account_id="probe-read", ip_hash="probe-ip")
        try:
            rl.limiter.hit("read", account_id="probe-read", ip_hash="probe-ip")
        except Exception as exc:  # noqa: BLE001
            assert getattr(exc, "status", None) == 429, exc
        else:
            raise AssertionError("第 11 次应当被限流")
    finally:
        limits_domain.reset()
