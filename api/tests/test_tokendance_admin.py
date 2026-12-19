"""观猹赛道名单：与甲方对账的唯一名单来源。

重点不是页面能不能打开，而是**导出的 CSV 能不能直接拿去对账**：
- 只列参评作品（非参评作品的地址是 None，绝不能被顺带导出去）
- 带 BOM（Excel 打开中文不乱码）
- 以 = + - @ 开头的字段必须转义，否则甲方在 Excel 里打开就是公式注入
"""

from __future__ import annotations

from tests.conftest import API, auth

ADMIN = auth("admin")


def _submit(client, account: str, **extra):
    body = {
        "title": "观猹名单作品",
        "description": "用来校验后台名单与导出的作品。",
        "category": "工具",
        "demoUrl": "https://example.com/demo",
        "tokenPay": True,
        **extra,
    }
    return client.post(f"{API}/works", headers=auth(account), json=body)


def test_list_only_participating_works(client) -> None:
    joined = _submit(
        client,
        "u-tda-1",
        tokendanceTrack=True,
        appUrl="https://tda1.example.com/app",
        modelSlug="deepseek-v3.2",
    )
    assert joined.status_code == 200, joined.text
    plain = _submit(client, "u-tda-2")
    assert plain.status_code == 200, plain.text

    page = client.get(f"{API}/admin/tokendance", headers=ADMIN)
    assert page.status_code == 200, page.text
    data = page.json()["data"]
    urls = [row["appUrl"] for row in data["items"]]
    assert urls == ["https://tda1.example.com/app"]
    assert data["total"] == 1
    assert "待甲方" in data["usageNote"]
    assert data["items"][0]["modelSlug"] == "deepseek-v3.2"


def test_csv_export_is_accounting_ready(client) -> None:
    created = _submit(
        client,
        "u-tda-3",
        tokendanceTrack=True,
        appUrl="https://tda3.example.com/app",
        modelSlug="=1+1",  # 故意用公式开头，验证导出转义
    )
    assert created.status_code == 200, created.text

    response = client.get(f"{API}/admin/tokendance.csv", headers=ADMIN)
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\xef\xbb\xbf")  # Excel 中文不乱码
    text = response.content.decode("utf-8-sig")
    assert "App URL" in text.splitlines()[0]
    assert "https://tda3.example.com/app" in text
    assert "'=1+1" in text  # 公式被加了前导单引号


def test_export_writes_audit(client) -> None:
    client.get(f"{API}/admin/tokendance.csv", headers=ADMIN)
    audit = client.get(f"{API}/admin/audit", headers=ADMIN, params={"limit": 50})
    actions = [row["action"] for row in audit.json()["data"]["items"]]
    assert "tokendance.export" in actions
