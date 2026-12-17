#!/usr/bin/env python3
"""对着一个跑起来的实例做全链路演练（只用标准库，服务器上也能直接跑）。

它模拟 6 个投资人 + 3 件作品，把「进页面 → 拿票 → 投票 → 分享 → 看榜 → 看钱包」
走一遍，并验两个最容易出事的点：

1. 同一件作品重复投：必须 409，而且余额不能被动过；
2. 账要平：余额 = 300 − 已投出的钱，钱包和持仓加起来必须对得上。

用法：
    python3 scripts/drill.py                      # 默认打 http://127.0.0.1:4411
    BASE_URL=http://115.190.122.24/vibe python3 scripts/drill.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:4411").rstrip("/")
EVENT = os.getenv("EVENT_ID", "vibe-2026")
API = f"{BASE_URL}/api/v1/events/{EVENT}"

failures: list[str] = []


def call(method: str, path: str, *, token: str | None = None, body: dict | None = None,
         device: str | None = None) -> tuple[int, dict]:
    url = path if path.startswith("http") else f"{API}{path}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if device:
        request.add_header("X-Device-Id", device)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return exc.code, {"raw": raw.decode(errors="replace")}


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'✅' if ok else '❌'} {label}{(' · ' + detail) if detail else ''}")
    if not ok:
        failures.append(label)


def open_session(index: int) -> tuple[str, str]:
    """一台新设备进页面：拿到活动 token 和 uid。"""
    device = f"drill-{uuid.uuid4().hex[:12]}-{index}"
    status, payload = call("POST", "/auth/session", body={}, device=device)
    assert status == 200, payload
    return payload["data"]["token"], payload["data"]["userId"]


def main() -> int:
    status, health = call("GET", f"{BASE_URL}/health")
    if status != 200:
        print(f"服务不可用：{status} {health}", file=sys.stderr)
        return 1
    phase = health["data"]["phase"]
    print(f"目标 {BASE_URL} · phase={phase} · version={health['data'].get('version')}\n")

    status, works = call("GET", "/works")
    listed = [row for row in works["data"]["items"] if row["status"] == "listed"]
    check("挂牌大厅有作品", len(listed) >= 3, f"{len(listed)} 件")
    if len(listed) < 3:
        return 1

    sessions = [open_session(index) for index in range(6)]
    check("6 个新设备各自拿到独立账号", len({uid for _, uid in sessions}) == 6)

    # 每人投 100（余额 300，投完还剩 200，不会触发「一次花光」限制）
    for index, (token, _uid) in enumerate(sessions[:3]):
        work = listed[index % len(listed)]["workId"]
        status, payload = call(
            "POST", f"/works/{work}/investments", token=token,
            body={"amount": 100, "comment": f"演练第 {index + 1} 号投资人的评语"},
        )
        check(f"投资人 {index + 1} 投票 {work}", status == 200, payload.get("error", {}).get("message", ""))

    token, uid = sessions[0]
    target = listed[0]["workId"]
    status, _ = call(
        "POST", f"/works/{target}/investments", token=token,
        body={"amount": 100, "comment": "同一件作品再投一次应该被拦"},
    )
    check("同作品重复投被拦（409）", status == 409, f"HTTP {status}")

    status, wallet = call("GET", "/wallet", token=token)
    data = wallet["data"]
    invested = sum(row["amount"] for row in data["holdings"])
    check("钱包账平（余额 + 已投 = 300）", data["balance"] + invested == 300,
          f"余额 {data['balance']} + 已投 {invested}")

    status, intent = call("POST", "/share/intents", token=token, body={})
    share_id = intent.get("data", {}).get("shareId")
    check("分享发钞：拿到分享单", status == 200 and bool(share_id))
    if share_id:
        status, claim = call("POST", "/share/claims", token=token, body={"shareId": share_id})
        after = claim.get("data", {}).get("balance")
        check("分享发钞：领到 1 张（+100 票）", status == 200 and after == 300, f"余额 200 → {after}")

    status, board = call("GET", "/rankings")
    items = board["data"]["items"]
    check("榜单可读", status == 200 and (board["data"]["hidden"] or bool(items)),
          "锁仓期隐藏" if board["data"].get("hidden") else f"{len(items)} 行")

    status, market = call("GET", "/market")
    check("大盘可读", status == 200, f"listed={market.get('data', {}).get('listed')}")

    status, report = call("GET", "/investor-report", token=token)
    check("投资人战绩可用", status == 200, report.get("data", {}).get("inviteCode", ""))

    print()
    if failures:
        print(f"演练失败 {len(failures)} 项：{', '.join(failures)}")
        return 1
    print("演练通过：主流程闭环，重复投票与账目都对得上。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
