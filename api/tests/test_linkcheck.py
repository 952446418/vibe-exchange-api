"""审核辅助：演示地址可达性探测。

这里不打真实外网（CI 没网络也不能挂），只验两件会出事的事：
内网地址必须被挡住（SSRF），探测结果必须留痕。
"""

from __future__ import annotations

from app.domain import linkcheck
from tests.conftest import API, auth

ADMIN = auth("admin")


def test_blocks_loopback_and_private_hosts() -> None:
    for url in (
        "http://127.0.0.1:5432/",
        "http://localhost/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
    ):
        result = linkcheck.check(url)
        assert result["ok"] is False, url
        assert result["status"] is None, url
        assert result["error"], url


def test_rejects_non_http_scheme() -> None:
    result = linkcheck.check("ftp://example.com/file")
    assert result["ok"] is False
    assert "http" in result["error"]


def test_admin_link_check_writes_audit(client, monkeypatch) -> None:
    monkeypatch.setattr(
        linkcheck,
        "check",
        lambda url, timeout=5.0: {
            "url": url,
            "ok": True,
            "status": 200,
            "latencyMs": 42,
            "error": "",
        },
    )
    response = client.get(f"{API}/admin/works/w-001/link-check", headers=ADMIN)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["ok"] is True
    assert data["status"] == 200
    assert data["latencyMs"] == 42

    audit = client.get(
        f"{API}/admin/audit", headers=ADMIN, params={"action": "work.linkcheck"}
    )
    assert [row["action"] for row in audit.json()["data"]["items"]] == ["work.linkcheck"]


def test_link_check_requires_admin(client) -> None:
    assert (
        client.get(f"{API}/admin/works/w-001/link-check", headers=auth("u-lc-no")).status_code
        == 403
    )


def test_link_check_unknown_work(client) -> None:
    assert (
        client.get(f"{API}/admin/works/w-999/link-check", headers=ADMIN).status_code == 404
    )
