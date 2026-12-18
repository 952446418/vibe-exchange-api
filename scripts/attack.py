#!/usr/bin/env python3
"""开盘前**攻击**演练：不是走流程，是照刷子的打法往死里打一遍。

和 `drill.py` 的分工：
- `drill.py` 验「正常用户能不能走通」
- 这里验「坏人想干的那些事，是不是都被挡住了」

覆盖的 12 类打法（每类都写清楚「想干什么 / 期望拦住 / 实际结果」）：

1. 疯狂开号（同 IP / 换设备 / 伪造 XFF 第一跳）
2. 登录爆破（同邮箱连错密码）
3. 自投自己的作品
4. 一次把余额花光（规则要求清零前投过 ≥2 件）
5. 评语灌水（太短 / 夹 HTML / 跨作品重复刷屏）
6. 改投绕圈（超过 3 次上限）
7. 给停牌作品注资
8. 越权访问后台（活动令牌 / 篡改令牌）
9. 幂等键重放（同 key 不同内容）
10. 分享奖励刷单（复用凭证 / 伪造凭证 / 撞每日上限）
11. 恶意与超长输入（javascript: 链接 / 5 千字标题 / 超 3 件挂牌）
12. 上传炸弹（超限 base64）

用法（本地起一个投票期实例再打，别直接打生产）：
    scripts/attack.sh
    BASE_URL=http://127.0.0.1:4412 python3 scripts/attack.py
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:4412").rstrip("/")
EVENT = os.getenv("EVENT_ID", "vibe-2026")
ADMIN_SECRET = os.getenv("VIBE_ADMIN_SECRET", "attack-secret")
API = f"{BASE_URL}/api/v1/events/{EVENT}"

passed: list[str] = []
failed: list[str] = []
noted: list[str] = []


def call(
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    device: str | None = None,
    ip: str | None = None,
    xff: str | None = None,
    key: str | None = None,
) -> tuple[int, dict]:
    url = path if path.startswith("http") else f"{API}{path}"
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if device:
        request.add_header("X-Device-Id", device)
    if ip:
        request.add_header("X-Real-IP", ip)
    if xff:
        request.add_header("X-Forwarded-For", xff)
    if key:
        request.add_header("Idempotency-Key", key)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return exc.code, {"raw": raw.decode(errors="replace")}
    except urllib.error.URLError as exc:
        # 大包被前置/服务直接断开，也算「没让过」，记成一次连接级拒绝
        return 0, {"raw": f"connection reset: {exc}"}


def check(label: str, ok: bool, detail: str = "") -> None:
    mark = "✅" if ok else "❌"
    print(f"{mark} {label}{(' · ' + detail) if detail else ''}")
    (passed if ok else failed).append(label)


def note(label: str, detail: str = "") -> None:
    print(f"⚠️  {label}{(' · ' + detail) if detail else ''}")
    noted.append(label)


def code(payload: dict) -> str:
    return str(payload.get("error", {}).get("code", ""))


def msg(payload: dict) -> str:
    return str(payload.get("error", {}).get("message", ""))


def guest(index: int = 0) -> tuple[str, str]:
    device = f"atk-{uuid.uuid4().hex[:12]}-{index}"
    status, payload = call("POST", "/auth/session", body={}, device=device)
    assert status == 200, payload
    return payload["data"]["token"], payload["data"]["userId"]


def admin_token() -> str | None:
    status, payload = call("POST", "/admin/session", body={"secret": ADMIN_SECRET})
    if status != 200:
        note("拿不到后台令牌，后台相关用例跳过", msg(payload))
        return None
    return payload["data"]["token"]


def approve(adm: str, work_id: str) -> bool:
    status, _ = call("POST", f"/admin/works/{work_id}/review", token=adm, body={"approve": True})
    return status == 200


def submit(token: str, title: str, demo: str = "https://example.com/demo") -> tuple[int, dict]:
    return call(
        "POST",
        "/works",
        token=token,
        key=f"atk-work-{uuid.uuid4().hex[:10]}",
        body={
            "title": title,
            "description": "攻击演练用的作品，描述要超过三十个字才能过内容校验，这里凑够长度。",
            "demoUrl": demo,
        },
    )


def vote(token: str, work_id: str, amount: int = 100, comment: str = "实际体验过，交互顺手，完成度不错") -> tuple[int, dict]:
    return call(
        "POST",
        f"/works/{work_id}/investments",
        token=token,
        key=f"atk-vote-{uuid.uuid4().hex[:10]}",
        body={"amount": amount, "comment": comment},
    )


# —— 1. 疯狂开号 ——
def attack_signup() -> None:
    print("\n【1】疯狂开号")
    ip = "203.0.113.77"
    first_429 = None
    for index in range(30):
        status, payload = call(
            "POST", "/auth/register", body={"nickname": f"刷子{index}"}, device=f"atk-bot-{index}", ip=ip
        )
        if status == 429:
            first_429 = index + 1
            break
    check("同 IP 连续开号被限流", first_429 is not None, f"第 {first_429} 个开始 429" if first_429 else "30 个全过")

    # 换设备号能不能绕？设备维度是另一条计数，但 IP 维度该继续拦
    status, payload = call("POST", "/auth/register", body={"nickname": "换设备"}, device="atk-brand-new-device", ip=ip)
    check("换设备号也绕不过 IP 额度", status == 429, f"HTTP {status}")

    # 伪造 XFF 第一跳：应用层必须认 X-Real-IP（nginx 覆写），不能被第一跳骗
    status, payload = call(
        "POST",
        "/auth/register",
        body={"nickname": "伪造头"},
        device="atk-forge-xff",
        ip=ip,
        xff=f"198.51.100.{index if False else 9}, {ip}",
    )
    check("伪造 X-Forwarded-For 第一跳无效", status == 429, f"HTTP {status} {code(payload)}")

    # 干净 IP 应该还能开（证明不是全局锁死）
    status, _ = call("POST", "/auth/register", body={"nickname": "正常用户"}, device=f"atk-clean-{uuid.uuid4().hex[:8]}", ip="203.0.113.201")
    check("干净 IP 仍可正常开号", status == 200, f"HTTP {status}")


# —— 2. 登录爆破 ——
def attack_login() -> None:
    print("\n【2】登录爆破")
    email = f"atk-{uuid.uuid4().hex[:8]}@vibe.local"
    status, payload = call("POST", "/auth/register", body={"email": email, "password": "GoodPass123"}, ip="203.0.113.210")
    assert status == 200, payload

    hit_429 = None
    leak = False
    wrong_password_msg = ""
    # 每次换一个 IP，模拟「代理池慢慢试同一个邮箱」——这一层不该被换 IP 绕过
    for index in range(20):
        status, payload = call(
            "POST",
            "/auth/login",
            body={"email": email, "password": f"wrong-{index}"},
            ip=f"198.51.100.{index + 1}",
        )
        text = msg(payload)
        if status != 429 and not wrong_password_msg:
            wrong_password_msg = text
        if "不存在" in text or "没有这个" in text:
            leak = True
        if status == 429:
            hit_429 = index + 1
            break
    check(
        "换 IP 也绕不过同邮箱登录限流",
        hit_429 is not None,
        f"第 {hit_429} 次开始 429" if hit_429 else "20 次全过（上限没生效）",
    )
    check("错误提示不泄露邮箱是否存在", not leak)

    status, payload = call("POST", "/auth/login", body={"email": "nobody@vibe.local", "password": "Whatever123"}, ip="203.0.113.211")
    unknown_msg = msg(payload)
    check(
        "不存在的邮箱与错密码提示一致（不可枚举）",
        unknown_msg == wrong_password_msg and bool(unknown_msg),
        f"错密码=「{wrong_password_msg}」 不存在=「{unknown_msg}」",
    )


# —— 3~6. 投票类作弊 ——
def attack_votes() -> None:
    print("\n【3】自投自己的作品")
    adm = admin_token()
    author, _ = guest(1)
    status, payload = submit(author, "作者自己的作品")
    work_id = payload.get("data", {}).get("workId")
    if not work_id:
        check("作者投稿成功（前置）", False, str(payload)[:120])
        return
    if adm:
        approve(adm, work_id)
    status, payload = vote(author, work_id, 100)
    check("给自己作品注资被拒", status == 403, f"HTTP {status} {msg(payload)}")

    print("\n【4】一次花光余额")
    greedy, _ = guest(2)
    status, works = call("GET", "/works", body=None)
    listed = [row["workId"] for row in works["data"]["items"] if row.get("status") == "listed"]
    if len(listed) >= 2:
        first, second = listed[0], listed[1]
        status, payload = vote(greedy, first, 300)
        check(
            "把余额一次花在 1 件上被拦",
            status == 400 and code(payload) == "POLICY_DIVERSIFY",
            f"HTTP {status} {code(payload)} {msg(payload)}",
        )
        status, payload = vote(greedy, first, 200)
        check("先押 200 到一件（允许）", status == 200, f"HTTP {status} {msg(payload)}")
        status, payload = vote(greedy, second, 100)
        check("第二件清零放行", status == 200, f"HTTP {status} {msg(payload)}")
    else:
        check("挂牌作品不足，跳过清零用例", False)

    print("\n【5】评语灌水")
    spammer, _ = guest(3)
    status, payload = vote(spammer, listed[0], 100, comment="好")
    check("评语不足 8 字被拒", status == 400, f"HTTP {status} {code(payload)}")

    status, payload = vote(spammer, listed[0], 100, comment='<script>alert(1)</script>实际用过还行')
    body = json.dumps(payload, ensure_ascii=False)
    check("评语夹 HTML 不放行", status == 400 or "<script>" not in body, f"HTTP {status} {code(payload)}")

    same = "这段评语会被复制粘贴到好几件作品下面充当刷屏素材"
    flags = []
    for work in listed[:3]:
        status, payload = vote(spammer, work, 0, comment=same) if False else vote(spammer, work, 0, comment=same)
        if payload.get("error"):
            flags.append(code(payload))
    status, risk = call("GET", "/admin/risk", token=adm) if adm else (0, {})
    caught = bool(risk.get("data", {}).get("items")) if risk else False
    check("重复评语留下风控痕迹", caught or bool(flags), f"risk命中={caught} 拒绝码={flags}" if (caught or flags) else "未命中，需人工关注")
    if not caught and not flags:
        note("重复评语未命中任何风控信号", "建议上线前把「同评语跨作品重复」加入 detector")

    print("\n【6】改投超过 3 次")
    switcher, _ = guest(4)
    if len(listed) >= 3:
        vote(switcher, listed[0], 100)
        rounds = []
        for i in range(4):
            target = listed[1 + (i % 2)]
            status, payload = call(
                "POST",
                "/portfolio/reallocate",
                token=switcher,
                key=f"atk-realloc-{uuid.uuid4().hex[:8]}",
                body={"fromWorkId": listed[0], "toWorkId": target, "amount": 100},
            )
            rounds.append(status)
        check("第 4 次改投被拦", rounds[-1] == 400, f"四次 HTTP {rounds}")
    else:
        check("挂牌作品不足，跳过改投用例", False)


# —— 7~9. 越权与重放 ——
def attack_privilege(adm: str | None) -> None:
    print("\n【7】给停牌作品注资")
    if adm:
        status, works = call("GET", "/works")
        listed = [row["workId"] for row in works["data"]["items"] if row.get("status") == "listed"]
        if listed:
            target = listed[-1]
            call("POST", f"/admin/works/{target}/status", token=adm, body={"status": "halted", "reason": "攻击演练"})
            investor, _ = guest(5)
            status, payload = vote(investor, target, 100)
            check("停牌作品拒绝注资", status in (400, 409), f"HTTP {status} {code(payload)}")
            call("POST", f"/admin/works/{target}/status", token=adm, body={"status": "listed"})
    else:
        note("没有后台令牌，跳过停牌用例")

    print("\n【8】越权访问后台")
    token, _ = guest(6)
    for path in ("/admin/users", "/admin/settlement", "/admin/accounts", "/admin/users"):
        status, payload = call("GET", path, token=token)
        check(f"活动令牌打不开 {path}", status in (401, 403), f"HTTP {status} {code(payload)}")

    tampered = token[:-4] + ("aaaa" if not token.endswith("aaaa") else "bbbb")
    status, payload = call("GET", "/admin/users", token=tampered)
    check("篡改签名的令牌被拒", status in (401, 403), f"HTTP {status} {code(payload)}")

    status, payload = call("PATCH", "/admin/params", token=token, body={"loginNotes": 999})
    check("活动令牌改不了发钞参数", status in (401, 403), f"HTTP {status} {code(payload)}")

    print("\n【9】幂等键重放")
    replay, _ = guest(7)
    status, works = call("GET", "/works")
    target = next(row["workId"] for row in works["data"]["items"] if row.get("status") == "listed")
    key = f"atk-idem-{uuid.uuid4().hex[:8]}"
    status, payload = call(
        "POST", f"/works/{target}/investments", token=replay, key=key,
        body={"amount": 100, "comment": "幂等演练第一次提交，评语够八个字"},
    )
    first_balance = payload.get("data", {}).get("balance")
    status2, payload2 = call(
        "POST", f"/works/{target}/investments", token=replay, key=key,
        body={"amount": 200, "comment": "同一个 key 换成不同金额试试"},
    )
    status3, wallet = call("GET", "/wallet", token=replay)
    spent = sum(row["amount"] for row in wallet.get("data", {}).get("holdings", []))
    check("同 key 重放不重复扣币", first_balance is None or (wallet.get("data", {}).get("balance") == first_balance),
          f"首投后余额 {first_balance} → 重放后 {wallet.get('data', {}).get('balance')}")
    check("同 key 改内容被拦或忽略", status2 in (200, 409), f"HTTP {status2}")
    check("账仍平（余额 + 持仓 = 300）", wallet.get("data", {}).get("balance", 0) + spent == 300,
          f"{wallet.get('data', {}).get('balance')} + {spent}")


# —— 10~12. 奖励刷单、恶意输入、上传 ——
def attack_rewards_and_inputs() -> None:
    print("\n【10】分享奖励刷单")
    farmer, _ = guest(8)
    claim_results = []
    for _ in range(4):
        status, intent = call("POST", "/share/intents", token=farmer, body={})
        share_id = intent.get("data", {}).get("shareId")
        if not share_id:
            claim_results.append(f"intent:{status}")
            continue
        status, payload = call("POST", "/share/claims", token=farmer, body={"shareId": share_id})
        claim_results.append(status)
    check(
        "每日分享上限 +3 生效",
        claim_results[:3] == [200, 200, 200] and claim_results[3] != 200,
        f"四次 HTTP {claim_results}",
    )

    reuser, _ = guest(10)
    status, intent = call("POST", "/share/intents", token=reuser, body={})
    share_id = intent.get("data", {}).get("shareId")
    first = call("POST", "/share/claims", token=reuser, body={"shareId": share_id})[0] if share_id else 0
    second = call("POST", "/share/claims", token=reuser, body={"shareId": share_id})[0] if share_id else 0
    check("同一凭证不能重复核销", first == 200 and second != 200, f"第一次 {first} · 第二次 {second}")

    forger, _ = guest(11)
    status, payload = call("POST", "/share/claims", token=forger, body={"shareId": "forged-share-id"})
    check("伪造分享凭证被拒", status in (400, 404), f"HTTP {status} {code(payload)}")

    print("\n【11】恶意与超长输入")
    evil, _ = guest(9)
    status, payload = submit(evil, "恶意链接作品", demo="javascript:alert(1)")
    check("javascript: 演示地址被拒", status == 400, f"HTTP {status} {code(payload)}")

    status, payload = submit(evil, "长" * 5000)
    check("5 千字标题被拒", status == 400, f"HTTP {status} {code(payload)}")

    status, payload = submit(evil, "相对路径", demo="/etc/passwd")
    check("相对路径演示地址被拒", status == 400, f"HTTP {status} {code(payload)}")

    limiter_hit = None
    for index in range(6):
        status, payload = submit(evil, f"第 {index} 件挂牌")
        if status == 409 and code(payload) == "WORK_LIMIT":
            limiter_hit = index + 1
            break
    check("单人挂牌上限生效", limiter_hit is not None, f"第 {limiter_hit} 件被拦" if limiter_hit else "6 件全过")

    print("\n【12】上传炸弹")
    bomb = base64.b64encode(b"\x00" * (6 * 1024 * 1024)).decode()
    status, payload = call("POST", "/uploads", token=evil, body={"data": bomb, "type": "image"})
    check("超 3MB 图片被拒", status in (0, 400, 413), f"HTTP {status or '断开'} {code(payload) or payload.get('raw', '')[:40]}")


def main() -> int:
    status, health = call("GET", f"{BASE_URL}/health")
    if status != 200:
        print(f"服务不可用：{status} {health}", file=sys.stderr)
        return 1
    data = health["data"]
    print(f"靶机 {BASE_URL} · phase={data.get('phase')} · version={data.get('version')}")
    if data.get("phase") != "voting":
        print("提示：非投票期，写接口会被关，很多用例会失败。用 scripts/attack.sh 起投票期实例。")
    adm = admin_token()
    if adm:
        # 演练预热：生产默认 submitUntil=开盘时刻，投票期投稿会全部「已截止」，
        # 后面自投、恶意输入这些用例就测不动了。这里只对一次性靶库放宽。
        status, payload = call(
            "PATCH",
            "/admin/params",
            token=adm,
            body={"submitUntil": "2026-12-29T10:00:00+08:00"},
        )
        print(f"热身：挂牌截止推迟到锁仓期 -> HTTP {status}")
    attack_signup()
    attack_login()
    attack_votes()
    attack_privilege(adm)
    attack_rewards_and_inputs()

    print(f"\n挡住 {len(passed)} 项 / 漏 {len(failed)} 项 / 待关注 {len(noted)} 项")
    if failed:
        print("没挡住：" + "；".join(failed))
    if noted:
        print("待关注：" + "；".join(noted))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
