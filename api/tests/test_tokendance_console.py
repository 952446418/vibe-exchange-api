"""观猹后台：全员视图、码池导入、导出、批量刷新。

测的是「运营拿到的数字能不能用」：
- 未绑定的用户必须显示 unboud 而不是 0 消耗（否则会被误读成"这个人没花钱"）；
- 码池重复导入不能把已有码覆盖成未用（会一码两发）；
- 导出的 CSV 带 BOM、公式被转义，且**不含任何 Key 片段**。
"""

from __future__ import annotations

from app.domain import tokendance as td
from app.store import store
from tests.conftest import API, auth

ADMIN = auth("admin")
KEY = "sk-console-0123456789abcdef"


def _bind(client, account: str, monkeypatch) -> None:
    monkeypatch.setattr(td, "exchange_key", lambda code, verifier: KEY)
    monkeypatch.setattr(td, "key_info", lambda key: {"name": "LinkGen", "expiresAt": None})
    monkeypatch.setattr(
        td, "balance", lambda key: {"credits": 111_000_000, "creditsUsed": 457_031, "balance": 110_542_969}
    )
    monkeypatch.setattr(
        td,
        "usage",
        lambda key, **kwargs: [
            {
                "user_id": "01KSV7ZM2R8SR565M5F4VYCEBM",
                "cost": 8,
                "model_slug": "glm-4.5-air",
                "app_url": "https://demo.example.com/app",
                "created_at": "2026-12-19T06:34:58Z",
            }
        ],
    )
    started = client.post(
        f"{API}/tokendance/authorize", headers=auth(account), params={"mode": "headless"}
    )
    state = started.json()["data"]["state"]
    bound = client.post(
        f"{API}/tokendance/bind",
        headers=auth(account),
        json={"code": "code-1234567890", "state": state},
    )
    assert bound.status_code == 200, bound.text


def test_users_view_marks_unbound_as_no_data(client, monkeypatch) -> None:
    _bind(client, "u-c1", monkeypatch)
    client.get(f"{API}/admin/users", headers=ADMIN)  # 确保 u-c2 还没建档
    client.post(
        f"{API}/works",
        headers=auth("u-c2"),
        json={
            "title": "没绑定的作品",
            "description": "只是用来把账号建出来。",
            "category": "工具",
            "demoUrl": "https://c2.example.com/app",
            "tokenPay": True,
        },
    )

    page = client.get(f"{API}/admin/tokendance/users", headers=ADMIN).json()["data"]
    rows = {row["accountId"]: row for row in page["items"]}
    assert rows["u-c1"]["bound"] is True
    assert rows["u-c1"]["userId"] == "01KSV7ZM2R8SR565M5F4VYCEBM"
    assert rows["u-c1"]["balance"] == 110.54
    assert rows["u-c1"]["calls7d"] >= 1
    assert rows["u-c2"]["bound"] is False
    assert rows["u-c2"]["balance"] is None
    assert "未绑定" in page["usageNote"]


def test_users_filter_bound_only(client, monkeypatch) -> None:
    _bind(client, "u-c1", monkeypatch)
    client.post(
        f"{API}/works",
        headers=auth("u-c2"),
        json={
            "title": "另一个作品",
            "description": "把第二个账号建出来。",
            "category": "工具",
            "demoUrl": "https://c2.example.com/app",
            "tokenPay": True,
        },
    )
    page = client.get(f"{API}/admin/tokendance/users?only=bound", headers=ADMIN).json()["data"]
    assert [row["accountId"] for row in page["items"]] == ["u-c1"]


def test_import_codes_is_idempotent_and_reports_duplicates(client) -> None:
    store.import_redemption_codes([("DUP-CODE-1", 58, "b1")])
    body = {
        "text": "NEW-CODE-1\nNEW-CODE-2,58,b1\nDUP-CODE-1\nbad code with spaces,abc\n# 注释行",
        "batch": "b1",
        "faceValue": 58,
    }
    result = client.post(f"{API}/admin/tokendance/codes/import", headers=ADMIN, json=body)
    assert result.status_code == 200, result.text
    data = result.json()["data"]
    assert data["added"] == 2
    assert data["duplicate"] == 1
    stats = store.redemption_stats()
    assert stats["unused"] == 3


def test_codes_csv_has_bom_and_escapes_formula(client) -> None:
    store.import_redemption_codes([("=cmd|calc", 58, "b9")])
    response = client.get(f"{API}/admin/tokendance/codes.csv", headers=ADMIN)
    assert response.status_code == 200
    assert response.content.startswith("\ufeff".encode("utf-8"))
    text = response.content.decode("utf-8-sig")
    assert "'=cmd|calc" in text
    assert "sk-" not in text


def test_refresh_single_user_updates_snapshot(client, monkeypatch) -> None:
    _bind(client, "u-c1", monkeypatch)
    monkeypatch.setattr(
        td, "balance", lambda key: {"credits": 200_000_000, "creditsUsed": 0, "balance": 200_000_000}
    )
    result = client.post(
        f"{API}/admin/tokendance/refresh",
        headers=ADMIN,
        json={"accountId": "u-c1"},
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["refreshed"] == 1
    assert store.tokendance_key("u-c1").balance == 200_000_000


def test_admin_endpoints_require_admin(client) -> None:
    response = client.get(f"{API}/admin/tokendance/users")
    assert response.status_code in (401, 403)
