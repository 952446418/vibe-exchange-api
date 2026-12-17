"""时间窗覆盖 + 审计署名/导出。

这两件事都是给运营在活动当口用的：开盘时间临时改、审计要能追到人。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.domain import window as window_domain

from .conftest import API


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("VIBE_ADMIN_SECRET", "test-admin-secret")
    from app.main import create_app

    with TestClient(create_app()) as instance:
        yield instance


def _login(client: TestClient, name: str | None = None) -> dict[str, str]:
    body: dict[str, str] = {"secret": "test-admin-secret"}
    if name:
        body["name"] = name
    res = client.post(f"{API}/admin/session", json=body)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['data']['token']}"}


def test_window_defaults_come_from_env(client: TestClient) -> None:
    admin = _login(client)
    data = client.get(f"{API}/admin/window", headers=admin).json()["data"]
    assert data["overridden"] is False
    assert data["opensAt"].endswith("+08:00")
    assert data["defaults"]["closeAt"] == data["closeAt"]
    assert data["phase"] == "voting"


def test_patch_window_moves_phase_without_restart(client: TestClient) -> None:
    admin = _login(client)
    # 锁仓提前到 12/21 中午，此刻（12/22 10:00）应立刻锁仓
    res = client.patch(
        f"{API}/admin/window",
        headers=admin,
        json={
            "reallocateUntil": "2026-12-21T12:00:00+08:00",
            "closeAt": "2026-12-30T00:00:00+08:00",
        },
    )
    assert res.status_code == 200, res.text
    assert res.json()["data"]["phase"] == "locked"

    # 对外大盘同步切阶段（进程内缓存已失效）
    market = client.get(f"{API}/market").json()["data"]
    assert market["phase"] == "locked"


def test_patch_window_rejects_bad_order(client: TestClient) -> None:
    admin = _login(client)
    res = client.patch(
        f"{API}/admin/window", headers=admin, json={"opensAt": "2027-01-05T00:00:00+08:00"}
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "BAD_WINDOW_ORDER"


def test_patch_window_reset_restores_env(client: TestClient) -> None:
    admin = _login(client)
    client.patch(
        f"{API}/admin/window", headers=admin, json={"closeAt": "2026-12-30T00:00:00+08:00"}
    )
    assert window_domain.overridden() is True
    window_domain.invalidate()
    assert window_domain.current()["closeAt"].day == 30

    res = client.patch(f"{API}/admin/window", headers=admin, json={"reset": True})
    assert res.status_code == 200, res.text
    assert res.json()["data"]["overridden"] is False
    assert window_domain.current()["closeAt"] == window_domain.defaults()["closeAt"]


def test_window_change_is_audited(client: TestClient) -> None:
    admin = _login(client, name="李梨")
    client.patch(
        f"{API}/admin/window", headers=admin, json={"closeAt": "2026-12-30T00:00:00+08:00"}
    )
    rows = client.get(
        f"{API}/admin/audit", headers=admin, params={"action": "event.window"}
    ).json()["data"]["items"]
    assert rows and rows[0]["actorId"] == "admin/李梨"
    assert "closeAt" in rows[0]["detail"]


def test_audit_export_csv_has_bom_and_actor(client: TestClient) -> None:
    admin = _login(client, name="李梨")
    client.patch(
        f"{API}/admin/window", headers=admin, json={"closeAt": "2026-12-30T00:00:00+08:00"}
    )
    res = client.get(f"{API}/admin/audit/export", headers=admin)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    body = res.content.decode("utf-8")
    assert body.startswith("\ufeff")
    assert "操作人" in body and "admin/李梨" in body


def test_admin_session_without_name_keeps_plain_actor(client: TestClient) -> None:
    admin = _login(client)
    client.patch(
        f"{API}/admin/window", headers=admin, json={"closeAt": "2026-12-30T00:00:00+08:00"}
    )
    rows = client.get(
        f"{API}/admin/audit", headers=admin, params={"action": "event.window"}
    ).json()["data"]["items"]
    assert rows[0]["actorId"] == "admin"
