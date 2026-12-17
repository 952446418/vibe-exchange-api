"""运营手动干预：封号与停牌。

这两件事都是「出事了要立刻止血」的开关，所以口径要写清楚：
- 封号只停「继续作恶」的能力（投票、评语、投稿），已投的票不自动退——退不退按单条剔除走
- 停牌=退出榜单与结算，票保留；用停牌当清票按钮会被恢复一次就回去，等于没清
"""

from __future__ import annotations

from tests.conftest import API, auth

ADMIN = auth("admin")


def _listed_work(client) -> str:
    items = client.get(f"{API}/works", params={"status": "listed", "limit": 1}).json()["data"]["items"]
    return items[0]["workId"]


def _votes(client, work_id: str, account: str, amount: int = 100) -> int:
    return client.post(
        f"{API}/works/{work_id}/investments",
        headers={**auth(account), "Idempotency-Key": f"k-{account}-{work_id}-{amount}"},
        json={"amount": amount, "comment": "看好这件作品的交互与完成度"},
    ).status_code


def test_freeze_blocks_writes_and_unfreeze_restores(client) -> None:
    work_id = _listed_work(client)
    account = "u-ctl-1"
    assert _votes(client, work_id, account) == 200

    frozen = client.post(
        f"{API}/admin/users/{account}/status",
        headers=ADMIN,
        json={"status": "frozen", "reason": "同设备多号刷票"},
    )
    assert frozen.status_code == 200, frozen.text
    assert frozen.json()["data"]["status"] == "frozen"

    other = client.get(f"{API}/works", params={"status": "listed", "limit": 2}).json()["data"]["items"]
    blocked = client.post(
        f"{API}/works/{other[1]['workId']}/investments",
        headers={**auth(account), "Idempotency-Key": "k-frozen"},
        json={"amount": 100, "comment": "冻结期间不应该还能投票"},
    )
    assert blocked.status_code == 403, blocked.text

    back = client.post(
        f"{API}/admin/users/{account}/status", headers=ADMIN, json={"status": "active"}
    )
    assert back.status_code == 200
    assert _votes(client, other[1]["workId"], account) == 200


def test_admin_account_cannot_be_frozen(client) -> None:
    response = client.post(
        f"{API}/admin/users/admin/status", headers=ADMIN, json={"status": "frozen"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN"


def test_halt_stops_votes_and_leaves_settlement(client) -> None:
    work_id = _listed_work(client)
    assert _votes(client, work_id, "u-ctl-2") == 200

    ranked_before = client.get(f"{API}/admin/settlement", headers=ADMIN).json()["data"]["ranked"]
    assert any(row["workId"] == work_id for row in ranked_before)

    halted = client.post(
        f"{API}/admin/works/{work_id}/status",
        headers=ADMIN,
        json={"status": "halted", "reason": "版权投诉待核"},
    )
    assert halted.status_code == 200, halted.text
    assert halted.json()["data"]["status"] == "halted"

    # 停牌后不能再注资
    blocked = _votes(client, work_id, "u-ctl-3")
    assert blocked == 409
    # 也不再出现在结算名单里
    ranked_after = client.get(f"{API}/admin/settlement", headers=ADMIN).json()["data"]["ranked"]
    assert all(row["workId"] != work_id for row in ranked_after)

    restored = client.post(
        f"{API}/admin/works/{work_id}/status", headers=ADMIN, json={"status": "listed"}
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["haltedReason"] is None
    ranked_back = client.get(f"{API}/admin/settlement", headers=ADMIN).json()["data"]["ranked"]
    assert any(row["workId"] == work_id for row in ranked_back)


def test_pending_work_must_go_through_review(client) -> None:
    created = client.post(
        f"{API}/works",
        headers={**auth("u-ctl-4"), "Idempotency-Key": "k-pending"},
        json={
            "title": "待审作品",
            "description": "先提交再停牌应该被拦，得先过审",
            "category": "AI 工具",
            "coverUrl": "",
            "demoUrl": "https://example.com/",
            "tokenPay": False,
        },
    )
    work_id = created.json()["data"]["workId"]
    response = client.post(
        f"{API}/admin/works/{work_id}/status", headers=ADMIN, json={"status": "halted"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "WORK_PENDING_REVIEW"


def test_admin_works_list_filters_by_status(client) -> None:
    halted = client.get(f"{API}/admin/works", headers=ADMIN, params={"status": "halted"})
    assert halted.status_code == 200, halted.text
    assert halted.json()["data"]["total"] == 0

    work_id = _listed_work(client)
    client.post(f"{API}/admin/works/{work_id}/status", headers=ADMIN, json={"status": "halted"})
    halted = client.get(f"{API}/admin/works", headers=ADMIN, params={"status": "halted"}).json()["data"]
    assert [row["workId"] for row in halted["items"]] == [work_id]
    # 公开大厅不能再看到它
    public = client.get(f"{API}/works", params={"status": "listed", "limit": 50}).json()["data"]
    assert all(row["workId"] != work_id for row in public["items"])


def test_both_actions_are_audited(client) -> None:
    work_id = _listed_work(client)
    client.post(f"{API}/admin/works/{work_id}/status", headers=ADMIN, json={"status": "halted"})
    # 账号要先有：冻结一个从没出现过的 uid 应该是 404
    assert client.post(
        f"{API}/admin/users/u-ctl-5/status", headers=ADMIN, json={"status": "frozen"}
    ).status_code == 404
    client.get(f"{API}/me", headers=auth("u-ctl-5"))
    client.post(f"{API}/admin/users/u-ctl-5/status", headers=ADMIN, json={"status": "frozen"})
    audit = client.get(f"{API}/admin/audit", headers=ADMIN, params={"action": "work.status"}).json()
    assert audit["data"]["items"][0]["target"] == work_id
    users = client.get(f"{API}/admin/audit", headers=ADMIN, params={"action": "user.status"}).json()
    assert users["data"]["items"][0]["target"] == "u-ctl-5"
