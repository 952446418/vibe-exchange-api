"""自动停牌后台可配 + 用户名单导出。

守的底线：
1. 阈值默认值不改变上线前行为；改完 10 秒内（测试里立即）生效
2. 越界拒绝，别让人一把把窗口改成 0 秒导致人人都命中
3. 总开关 ops 能拨，阈值只有 owner 能改——把阈值调松等于放刷票进来
4. 用户导出与列表同口径：筛什么导什么，且每次导出留审计
"""

from __future__ import annotations

import csv
import io
import os

from app.domain import autofuse as autofuse_domain
from app.domain.clock import set_clock
from app.store import store
from tests.conftest import API, auth

SECRET = os.environ.get("VIBE_ADMIN_SECRET", "test-admin-secret")
OWNER = {"email": "owner@vibe.test", "name": "李梨", "password": "OwnerPass123", "role": "owner"}
OPS = {"email": "ops@vibe.test", "name": "运营小王", "password": "OpsPass1234", "role": "ops"}


def _owner(client) -> dict[str, str]:
    res = client.post(f"{API}/admin/session", json={"secret": SECRET, "name": "李梨"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['token']}"}


def _ops(client) -> dict[str, str]:
    owner = _owner(client)
    assert client.post(f"{API}/admin/accounts", json=OPS, headers=owner).status_code == 201
    res = client.post(f"{API}/admin/login", json={"email": OPS["email"], "password": OPS["password"]})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['token']}"}


def test_defaults_unchanged(client) -> None:
    r = client.get(f"{API}/admin/autofuse", headers=_owner(client))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["enabled"] is True
    assert data["windowMinutes"] == 30
    assert data["minSamples"] == 6
    assert data["ratio"] == 0.6
    assert data["minFlaggedAccounts"] == 4
    assert data["overridden"] is False


def test_owner_patch_takes_effect_and_can_reset(client) -> None:
    header = _owner(client)
    r = client.patch(
        f"{API}/admin/autofuse",
        headers=header,
        json={"ratio": 0.8, "minSamples": 10},
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["ratio"] == 0.8
    assert data["minSamples"] == 10
    assert data["overridden"] is True
    # 真生效在域层，不只是接口回显
    assert autofuse_domain.current()["ratio"] == 0.8

    r = client.patch(f"{API}/admin/autofuse", headers=header, json={"reset": True})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["overridden"] is False
    assert autofuse_domain.current()["ratio"] == 0.6


def test_out_of_range_rejected(client) -> None:
    header = _owner(client)
    r = client.patch(f"{API}/admin/autofuse", headers=header, json={"ratio": 0.99})
    assert r.status_code == 400, r.text
    r = client.patch(f"{API}/admin/autofuse", headers=header, json={"windowMinutes": 1})
    assert r.status_code == 400, r.text
    assert autofuse_domain.current()["ratio"] == 0.6


def test_ops_can_toggle_but_not_tune_thresholds(client) -> None:
    header = _ops(client)
    assert client.patch(f"{API}/admin/autofuse", headers=header, json={"enabled": False}).status_code == 200
    assert autofuse_domain.enabled() is False

    assert client.patch(f"{API}/admin/autofuse", headers=header, json={"ratio": 0.9}).status_code == 403
    assert client.patch(f"{API}/admin/autofuse", headers=header, json={"reset": True}).status_code == 403
    # 被拒的写不能改到库里
    assert autofuse_domain.current()["ratio"] == 0.6


def test_configured_thresholds_drive_evaluate() -> None:
    """阈值改了要真的影响判定：6 票 4 张可疑，默认停；阈值抬到 0.9 就不停。"""
    work = "w-af-1"
    for i in range(6):
        store.add_investment(
            account_id=f"u-af-{i}",
            work_id=work,
            amount=100,
            comment="这条评语只为了占位，长度足够通过校验",
            flags=["FRESH_ACCOUNT"] if i < 4 else None,
        )
    set_clock("2026-12-22T10:05:00+08:00")
    autofuse_domain.invalidate()
    should_halt, reason = autofuse_domain.evaluate(work, store)
    assert should_halt is True
    assert "6 票" in reason

    autofuse_domain.save_settings({"ratio": 0.9})
    assert autofuse_domain.evaluate(work, store)[0] is False


def _seed_users(client) -> None:
    """走真实注册/投票路径造人：本地账号带邮箱，dev 账号来源不同，方便验筛选。"""
    reg = client.post(
        f"{API}/auth/register",
        json={"email": "ming@vibe.test", "password": "MingPass1234", "nickname": "小明"},
        headers={"X-Device-Id": "dev-ming"},
    )
    assert reg.status_code == 200, reg.text
    client.post(
        f"{API}/auth/register",
        json={"email": "hong@vibe.test", "password": "HongPass1234", "nickname": "小红"},
        headers={"X-Device-Id": "dev-hong"},
    )
    # dev 身份的门票：最省事的一个旁观用户
    assert client.get(f"{API}/me", headers=auth("u-exp-dev")).status_code == 200


def test_users_export_matches_filters_and_is_audited(client) -> None:
    _seed_users(client)
    header = _owner(client)

    r = client.get(f"{API}/admin/users/export", headers=header)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))
    assert rows[0][:4] == ["用户ID", "昵称", "邮箱", "来源"]
    assert len(rows) == 4  # 表头 + 2 个注册用户 + 1 个 dev 用户
    by_nick = {row[1]: row for row in rows[1:]}
    ming = by_nick["小明"]
    assert ming[2] == "ming@vibe.test"
    assert ming[5] == "旁观"
    assert ming[6] == "300"

    # 筛什么导什么：关键词只留一条
    only_keyword = client.get(f"{API}/admin/users/export", headers=header, params={"q": "小红"})
    rows = list(csv.reader(io.StringIO(only_keyword.text.lstrip("\ufeff"))))
    assert [row[1] for row in rows[1:]] == ["小红"]

    audit = [row for row in store.audit_page(limit=50) if row.action == "users.export"]
    assert len(audit) == 2
    assert any("3 个用户" in (row.detail or "") for row in audit)


def test_export_neutralizes_formula_cells(client) -> None:
    """昵称是用户自己填的：导出后在 Excel/WPS 里不能变成公式。"""
    evil = "=cmd|' /C calc'!A0"
    reg = client.post(
        f"{API}/auth/register",
        json={"email": "evil@vibe.test", "password": "EvilPass1234", "nickname": evil},
        headers={"X-Device-Id": "dev-evil"},
    )
    assert reg.status_code == 200, reg.text

    csv_text = client.get(f"{API}/admin/users/export", headers=_owner(client)).text
    rows = list(csv.reader(io.StringIO(csv_text.lstrip("\ufeff"))))
    nick_cell = next(row[1] for row in rows[1:] if "cmd" in row[1])
    assert nick_cell.startswith("'="), nick_cell
    assert not nick_cell.startswith("=")


def test_user_stats_many_matches_single(client) -> None:
    """批量聚合必须和单人聚合同口径，否则用户页与导出会算出不同标签。"""
    for i in range(3):
        client.get(f"{API}/me", headers=auth(f"u-many-{i}"))
    client.post(
        f"{API}/works/w-001/investments",
        headers=auth("u-many-0"),
        json={"amount": 100, "comment": "批量聚合口径对齐用的一条评语，长度够"},
    )
    uids = ["u-many-0", "u-many-1", "u-many-2"]
    many = store.user_stats_many(uids)
    for uid in uids:
        assert many[uid] == store.user_stats(uid)
    # 不认识的 uid 也给一份零值，别让调用方拿到 KeyError
    assert store.user_stats_many(["u-nobody"])["u-nobody"]["votesCast"] == 0
