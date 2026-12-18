"""后台用户列表的身份标签：**行为派生，不是权限**。

口径（和规则文档一致）：人人是投资人，作者也能投别人的票。
所以不做互斥角色，只按「有没有作品 / 有没有投票」算一个标签给运营筛人。
"""

from __future__ import annotations

from tests.conftest import API, auth

ADMIN = auth("admin")


def _approve(client, work_id: str) -> None:
    """新投稿是 pending，不过审进不了大厅、也没法被投。"""
    response = client.post(
        f"{API}/admin/works/{work_id}/review",
        headers=ADMIN,
        json={"approve": True},
    )
    assert response.status_code == 200, response.text


def _submit(client, account: str, title: str) -> str:
    response = client.post(
        f"{API}/works",
        headers={**auth(account), "Idempotency-Key": f"k-work-{account}"},
        json={
            "title": title,
            "description": "一个用来验证后台身份标签的作品，描述写满三十个字以上避免校验不通过。",
            "demoUrl": "https://example.com/demo",
        },
    )
    assert response.status_code == 200, response.text
    work_id = response.json()["data"]["workId"]
    _approve(client, work_id)
    return work_id


def _vote(client, work_id: str, account: str) -> None:
    response = client.post(
        f"{API}/works/{work_id}/investments",
        headers={**auth(account), "Idempotency-Key": f"k-vote-{account}-{work_id}"},
        json={"amount": 100, "comment": "实际用过，交互顺手，细节完成度不错"},
    )
    assert response.status_code == 200, response.text


def _rows(client, **params) -> dict[str, str]:
    response = client.get(f"{API}/admin/users", headers=ADMIN, params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return {row["accountId"]: row["identity"] for row in response.json()["data"]["items"]}


def test_identity_follows_behavior_not_assigned_role(client) -> None:
    work_id = _submit(client, "u-id-creator", "身份标签样本作品")
    _vote(client, work_id, "u-id-voter")

    rows = _rows(client)
    assert rows["u-id-creator"] == "creator"
    assert rows["u-id-voter"] == "investor"


def test_creator_can_also_invest_and_becomes_both(client) -> None:
    """作者自己投别人 → 双身份。规则允许，不能因为「作者身份」就禁投。"""
    mine = _submit(client, "u-id-both", "双身份样本作品")
    _submit(client, "u-id-other", "别人的样本作品")
    others = client.get(f"{API}/works", params={"limit": 50}).json()["data"]["items"]
    target = next(item["workId"] for item in others if item["workId"] != mine)

    _vote(client, target, "u-id-both")

    assert _rows(client)["u-id-both"] == "both"


def test_identity_filter_narrows_list(client) -> None:
    work_id = _submit(client, "u-id-f1", "筛选样本作品")
    _vote(client, work_id, "u-id-f2")

    creators = _rows(client, identity="creator")
    assert "u-id-f1" in creators and "u-id-f2" not in creators

    investors = _rows(client, identity="investor")
    assert "u-id-f2" in investors and "u-id-f1" not in investors

    # 双身份不该被 creator / investor 任一筛选重复计入，只有 both 能看到
    assert "u-id-both" not in creators


def test_bad_identity_filter_is_rejected(client) -> None:
    response = client.get(f"{API}/admin/users", headers=ADMIN, params={"identity": "admin"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_ARGUMENT"
