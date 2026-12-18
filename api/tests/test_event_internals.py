"""本期补齐的内部能力：钱包流水、我的作品、发钞参数、自动熔断、评语研报、发奖台账。

这些都不依赖主站票据或观猹 TokenPay，属于「没有外部同学配合也必须做对」的部分。
"""

from __future__ import annotations

from tests.conftest import API, auth

ADMIN = auth("admin")


def _listed_work(client, index: int = 0) -> str:
    items = client.get(f"{API}/works", params={"limit": 5}).json()["data"]["items"]
    return items[index]["workId"]


def _votes(client, work_id: str, account: str, amount: int = 100) -> dict:
    return client.post(
        f"{API}/works/{work_id}/investments",
        headers={**auth(account), "Idempotency-Key": f"k-{account}-{work_id}-{amount}"},
        json={"amount": amount, "comment": "看完体验流程，交互顺，愿意押一票"},
    ).json()


# —— 钱包流水 ——


def test_ledger_records_grant_vote_and_refund(client) -> None:
    account = "u-ledger-1"
    work_id = _listed_work(client)
    _votes(client, work_id, account)

    body = client.get(f"{API}/wallet/ledger", headers=auth(account)).json()["data"]
    kinds = [item["kind"] for item in body["items"]]
    assert "grant.initial" in kinds
    assert "vote" in kinds
    vote = next(item for item in body["items"] if item["kind"] == "vote")
    assert vote["delta"] == -100
    assert vote["label"] == "投资投票"
    assert vote["balanceAfter"] == 200
    assert body["balance"] == 200

    # 后台剔除这一票，钱原路退回，流水里要能看到
    investment_id = client.get(
        f"{API}/admin/risk", headers=ADMIN, params={"limit": 50}
    ).json()["data"]["items"][0]["investmentId"]
    excluded = client.post(
        f"{API}/admin/investments/{investment_id}/exclude",
        headers=ADMIN,
        json={"reason": "测试剔除"},
    )
    assert excluded.status_code == 200, excluded.text

    after = client.get(f"{API}/wallet/ledger", headers=auth(account)).json()["data"]
    refund = next(item for item in after["items"] if item["kind"] == "refund.exclude")
    assert refund["delta"] == 100
    assert after["balance"] == 300


def test_ledger_shows_expired_on_close(client) -> None:
    from app.domain.clock import set_clock

    account = "u-ledger-2"
    client.post(f"{API}/auth/session", json={"accountId": account, "nickname": "收尾"})
    set_clock("2027-01-02T10:00:00+08:00")
    body = client.get(f"{API}/wallet/ledger", headers=auth(account)).json()["data"]
    assert body["expired"] is True
    assert body["expiredAmount"] == 300


# —— 我的作品 ——


def test_my_works_returns_status_and_reject_reason(client) -> None:
    account = "u-mine-1"
    created = client.post(
        f"{API}/works",
        headers={**auth(account), "Idempotency-Key": "mine-1"},
        json={
            "title": "我的第一件作品",
            "description": "做一个能自动整理会议纪要的小工具",
            "demoUrl": "https://example.com/demo",
            "category": "工具",
        },
    )
    assert created.status_code == 200, created.text
    work_id = created.json()["data"]["workId"]

    mine = client.get(f"{API}/me/works", headers=auth(account)).json()["data"]
    assert len(mine) == 1
    assert mine[0]["workId"] == work_id
    assert mine[0]["status"] == "pending"
    assert mine[0]["reviewStatus"] == "pending"

    rejected = client.post(
        f"{API}/admin/works/{work_id}/review",
        headers=ADMIN,
        json={"decision": "reject", "reason": "封面与作品不符，请补充演示视频"},
    )
    assert rejected.status_code == 200, rejected.text

    mine = client.get(f"{API}/me/works", headers=auth(account)).json()["data"]
    assert mine[0]["reviewStatus"] == "rejected"
    assert "封面" in mine[0]["rejectReason"]

    # 改稿重提：状态回到待审
    edited = client.put(
        f"{API}/works/{work_id}",
        headers=auth(account),
        json={"description": "已补充演示视频与截图，重新提交审核"},
    )
    assert edited.status_code == 200, edited.text
    mine = client.get(f"{API}/me/works", headers=auth(account)).json()["data"]
    assert mine[0]["reviewStatus"] == "pending"


def test_submit_rejected_after_deadline(client) -> None:
    from app.domain import params as params_domain

    assert (
        client.patch(
            f"{API}/admin/params",
            headers=ADMIN,
            json={"submitUntil": "2026-12-20T23:59:00+08:00"},
        ).status_code
        == 200
    )
    params_domain.invalidate()

    response = client.post(
        f"{API}/works",
        headers={**auth("u-late"), "Idempotency-Key": "late-1"},
        json={
            "title": "压线提交",
            "description": "挂牌期已过，不该再收新作品",
            "demoUrl": "https://example.com/late",
            "category": "其他",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "WORK_WINDOW_CLOSED"


# —— 发钞参数 ——


def test_params_patch_and_reset(client) -> None:
    before = client.get(f"{API}/admin/params", headers=ADMIN).json()["data"]
    assert before["initialNotes"] == 3
    assert before["noteValue"] == 100
    assert before["overridden"] is True  # 夹具把挂牌截止放宽过

    patched = client.patch(
        f"{API}/admin/params", headers=ADMIN, json={"initialNotes": 2, "shareDailyLimit": 1}
    )
    assert patched.status_code == 200, patched.text
    data = patched.json()["data"]
    assert data["initialNotes"] == 2
    assert data["shareDailyLimit"] == 1

    # 新用户按新额度发钞
    client.post(f"{API}/auth/session", json={"accountId": "u-param-1", "nickname": "新人"})
    ledger = client.get(f"{API}/wallet/ledger", headers=auth("u-param-1")).json()["data"]
    assert ledger["balance"] == 200

    reset = client.patch(f"{API}/admin/params", headers=ADMIN, json={"reset": True})
    assert reset.status_code == 200
    after = reset.json()["data"]
    assert after["initialNotes"] == 3
    assert after["overridden"] is False

    audit = client.get(f"{API}/admin/audit", headers=ADMIN, params={"limit": 50}).json()["data"][
        "items"
    ]
    assert any(row["action"] == "params.update" for row in audit)
    assert any(row["action"] == "params.reset" for row in audit)


def test_params_rejects_out_of_range(client) -> None:
    response = client.patch(f"{API}/admin/params", headers=ADMIN, json={"initialNotes": 99})
    assert response.status_code == 400, response.text


# —— 自动熔断 ——


def test_autofuse_halts_work_on_flag_ratio(client) -> None:
    from app.domain import autofuse
    from app.domain.clock import now
    from app.store import store

    work_id = _listed_work(client, index=1)
    for index in range(6):
        store.add_investment(
            account_id=f"u-bot-{index}",
            work_id=work_id,
            amount=100,
            comment="同一句评语反复刷",
            idempotency_key=None,
            ip_hash="same-ip",
            device_id=None,
            flags=["IP_CLUSTER", "COPIED_COMMENT"],
        )

    should_halt, reason = autofuse.evaluate(work_id, store, moment=now())
    assert should_halt is True
    assert "异动停牌复核中" in reason

    assert autofuse.apply(work_id, store) is not None
    assert store.get_work(work_id).status == "halted"

    # 后台复核后可恢复上架
    restored = client.post(
        f"{API}/admin/works/{work_id}/status", headers=ADMIN, json={"status": "listed"}
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["data"]["status"] == "listed"


def test_autofuse_ignores_small_samples(client) -> None:
    from app.domain import autofuse
    from app.store import store

    work_id = _listed_work(client, index=2)
    for index in range(3):
        store.add_investment(
            account_id=f"u-small-{index}",
            work_id=work_id,
            amount=100,
            comment="样本太小不该停牌",
            idempotency_key=None,
            ip_hash="ip",
            device_id=None,
            flags=["FRESH_ACCOUNT"],
        )
    should_halt, _ = autofuse.evaluate(work_id, store)
    assert should_halt is False


# —— 评语研报与发奖台账 ——


def test_comments_export_csv(client) -> None:
    account = "u-comment-1"
    work_id = _listed_work(client)
    _votes(client, work_id, account)

    response = client.get(f"{API}/admin/comments/export", headers=ADMIN)
    assert response.status_code == 200
    assert response.content.startswith("\ufeff".encode())
    text = response.content.decode("utf-8-sig")
    assert "作品编号" in text
    assert "看完体验流程" in text


def test_award_grants_ledger(client) -> None:
    created = client.post(
        f"{API}/admin/awards",
        headers=ADMIN,
        json={
            "award": "2026 年度 Vibe 王 Top 1",
            "recipient": "猫宇航员",
            "form": "token_pack",
            "credential": "TP-2026-0001",
            "note": "线下颁奖现场直充",
        },
    )
    assert created.status_code == 200, created.text
    grant = created.json()["data"]
    assert grant["status"] == "pending"
    assert grant["createdBy"].startswith("admin")

    patched = client.patch(
        f"{API}/admin/awards/{grant['grantId']}",
        headers=ADMIN,
        json={"status": "sent", "credential": "TP-2026-0001-已核销"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["data"]["status"] == "sent"

    listed = client.get(f"{API}/admin/awards", headers=ADMIN).json()["data"]
    assert listed[0]["grantId"] == grant["grantId"]
    assert listed[0]["status"] == "sent"

    missing = client.patch(
        f"{API}/admin/awards/not-exist", headers=ADMIN, json={"status": "sent"}
    )
    assert missing.status_code == 404


def test_autofuse_kill_switch(client, monkeypatch) -> None:
    """运营遇到误伤要能一键关掉自动停牌，而不是等改代码发版。"""
    from app.domain import autofuse

    monkeypatch.setenv("VIBE_AUTOFUSE", "0")
    # 配置带 10 秒进程内缓存：改完 env/后台都要先让缓存失效，否则读到旧值
    autofuse.invalidate()
    assert autofuse.apply("whatever", store=None) is None
    monkeypatch.setenv("VIBE_AUTOFUSE", "1")
    autofuse.invalidate()
    assert autofuse.enabled() is True
