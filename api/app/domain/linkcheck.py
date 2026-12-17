"""审核辅助：判断投稿的演示地址是不是真能打开。

为什么不在投稿接口里同步校验：投稿是用户操作，一个卡住的第三方站点会把请求拖到超时，
用户看到的是「提交失败」，实际是我们替他站背锅。所以这里做成审核时按需点一下。

安全上必须防 SSRF：活动面向公网，任何人可以填 `http://127.0.0.1:5432` 让我们去探内网。
因此先解析域名，落进私有/回环/链路本地/保留网段一律拒绝，再发请求。
"""

from __future__ import annotations

import ipaddress
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 5.0
UA = "LinkGenVibeReview/1.0 (+https://linkgen.cc)"


def _host_blocked(host: str) -> str:
    """返回拒绝原因；空串表示可以访问。"""
    if not host:
        return "地址缺少主机名"
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return "域名解析失败"
    for info in infos:
        raw = info[4][0]
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        # 内网、回环、链路本地、保留段都不允许探测
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return "地址指向内网，已拒绝探测"
    return ""


def check(url: str, timeout: float = TIMEOUT) -> dict:
    parsed = urllib.parse.urlsplit(url or "")
    if parsed.scheme not in ("http", "https"):
        return {"url": url, "ok": False, "status": None, "latencyMs": 0, "error": "只支持 http/https"}

    reason = _host_blocked(parsed.hostname or "")
    if reason:
        return {"url": url, "ok": False, "status": None, "latencyMs": 0, "error": reason}

    # 先 HEAD，很多站点不认 HEAD 再退回 GET（只取首包，不读 body）
    started = time.perf_counter()
    last_error = ""
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status = response.status
                latency = int((time.perf_counter() - started) * 1000)
                return {
                    "url": url,
                    "ok": status < 400,
                    "status": status,
                    "latencyMs": latency,
                    "error": "",
                }
        except urllib.error.HTTPError as exc:
            latency = int((time.perf_counter() - started) * 1000)
            # 405/403 只能说明它不喜欢这个方法，站点本身是活的，按「能打开」算
            if method == "HEAD" and exc.code in (403, 405, 501):
                last_error = f"HEAD 被拒（{exc.code}）"
                continue
            return {
                "url": url,
                "ok": False,
                "status": exc.code,
                "latencyMs": latency,
                "error": f"返回 {exc.code}",
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            reason_text = getattr(exc, "reason", exc)
            last_error = f"无法连接（{reason_text}）"
            break
    return {
        "url": url,
        "ok": False,
        "status": None,
        "latencyMs": int((time.perf_counter() - started) * 1000),
        "error": last_error or "无法连接",
    }
