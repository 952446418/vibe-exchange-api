"""事务邮件发送（Resend）。

只发三类：找回密码验证码、后台测试信、以后可能加的审核结果通知。
不做营销群发——`mail.lilipear.com` 的信誉是所有应用共用的，一个应用被举报，
别的应用的验证码也会进垃圾箱。

配置（都在服务器 .env，Key 不进仓库）：
- `VIBE_RESEND_API_KEY`：Resend 后台给本应用单独建的 Key（Sending access，`re_` 开头）
- `VIBE_MAIL_FROM`：发件人，默认 `LinkGen 2026 Vibe 年度小赏 <vibe@mail.lilipear.com>`
- `VIBE_MAIL_MOCK=1`：不发真信，只把内容打进日志（本地/演练用）

没配 Key 时不报错、不抛异常，`send()` 直接返回 None，由调用方决定怎么提示——
活动开不了盘比「发不出验证码」严重得多，不能因为邮件挂掉把登录链路拖死。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

RESEND_ENDPOINT = "https://api.resend.com/emails"
DEFAULT_FROM = "LinkGen 2026 Vibe 年度小赏 <vibe@mail.lilipear.com>"
TIMEOUT = 10


class MailError(RuntimeError):
    """发信失败。`status` 是 HTTP 状态码，0 表示网络层没打通。"""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


def api_key() -> str:
    return os.getenv("VIBE_RESEND_API_KEY", "").strip()


def sender() -> str:
    return os.getenv("VIBE_MAIL_FROM", "").strip() or DEFAULT_FROM


def mocked() -> bool:
    return os.getenv("VIBE_MAIL_MOCK", "").strip().lower() in {"1", "true", "yes", "on"}


def enabled() -> bool:
    """能不能真发信。前端据此决定「忘记密码」是否可用。"""
    return bool(api_key()) or mocked()


def status() -> dict:
    return {
        "enabled": enabled(),
        "mocked": mocked(),
        "from": sender(),
        "reason": "" if enabled() else "未配置 VIBE_RESEND_API_KEY",
    }


def send(*, to: str, subject: str, text: str, html: str | None = None) -> str | None:
    """发一封纯事务邮件，成功返回 Resend 的 id；没配置或 mock 时返回 None。"""
    if mocked():
        print(f"[mail:mock] to={to} subject={subject!r}\n{text}")
        return None
    key = api_key()
    if not key:
        return None

    payload: dict = {"from": sender(), "to": [to], "subject": subject, "text": text}
    if html:
        payload["html"] = html
    request = urllib.request.Request(
        RESEND_ENDPOINT,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            # 必须显式带 UA：urllib 默认的 `Python-urllib/3.x` 会被 Resend 前面的
            # Cloudflare 当成爬虫直接 403（返回 `error code: 1010`），跟 Key 无关
            "User-Agent": "vibe-exchange/1.0 (+https://linkgen.dev)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            body = json.loads(response.read() or b"{}")
            return body.get("id")
    except urllib.error.HTTPError as exc:  # HTTPError 是 URLError 子类，必须先捕
        detail = exc.read()[:300].decode("utf-8", "replace")
        raise MailError(f"Resend 返回 {exc.code}：{detail}", status=exc.code) from None
    except urllib.error.URLError as exc:
        raise MailError(f"连不上 Resend：{exc.reason}") from None
    except TimeoutError:
        raise MailError("连 Resend 超时") from None


def send_reset_code(to: str, code: str, ttl_minutes: int) -> str | None:
    """找回密码验证码。单独包一层，测试里猴子补丁只换这一个函数就能拿到明文码。"""
    subject = f"{code} 是你的验证码｜Vibe 年度小赏"
    text = (
        f"你的验证码：{code}\n\n"
        f"{ttl_minutes} 分钟内有效，只能用来重置 Vibe 年度小赏的登录密码。\n"
        "不是你本人操作就忽略这封邮件，密码不会被改。\n\n"
        "—— LinkGen · 2026 Vibe 年度小赏"
    )
    html = f"""\
<div style="font:15px/1.7 -apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;color:#1a1a1a">
  <p>你的验证码：</p>
  <p style="font:600 32px/1.2 ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:6px;margin:8px 0 16px">{code}</p>
  <p style="color:#666">{ttl_minutes} 分钟内有效，只能用来重置 Vibe 年度小赏的登录密码。</p>
  <p style="color:#666">不是你本人操作就忽略这封邮件，密码不会被改。</p>
  <p style="color:#999;margin-top:24px">LinkGen · 2026 Vibe 年度小赏</p>
</div>"""
    return send(to=to, subject=subject, text=text, html=html)


def send_test(to: str) -> str | None:
    subject = "Vibe 年度小赏：测试邮件"
    text = (
        "这封信是运营后台点的「发送测试」。\n"
        "能收到说明 Resend 的 Key 与发件域名都配对了；收不到先查垃圾箱，再看后台 Emails 日志。"
    )
    return send(to=to, subject=subject, text=text)
