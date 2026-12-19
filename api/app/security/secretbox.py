"""用户授权给我们的第三方 Key（目前只有观猹）的对称加密。

为什么不直接存明文：这把 Key 能花用户自己的钱，数据库备份、慢查询日志、导出
任何一处漏出去都是事故。用 Fernet（AES-128-CBC + HMAC-SHA256，带版本与时间戳），
密文自带完整性校验，改一个字节就解不开。

密钥来源 `VIBE_KEY_ENC_SECRET`（任意长度字符串，内部 SHA-256 派生 32 字节）。
**这个值丢了，所有绑定都作废，用户要重新授权**，所以上线时写进 `.env` 并跟
数据库备份分开保管。
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

_DEV_FALLBACK = "vibe-dev-only-insecure-key-enc-secret"


def _secret() -> str:
    raw = os.getenv("VIBE_KEY_ENC_SECRET", "").strip()
    if raw:
        return raw
    # 开发/测试没配就用固定值，保证本地重启后还能解开自己写的密文
    logger.warning("VIBE_KEY_ENC_SECRET 未配置，使用开发默认密钥；生产必须配置")
    return _DEV_FALLBACK


def _fernet() -> Fernet:
    digest = hashlib.sha256(_secret().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    """解不开说明密钥轮换过或密文被改过；抛 ValueError 让上层把绑定标成失效。"""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("密钥无法解密（VIBE_KEY_ENC_SECRET 可能已更换）") from exc


def mask(key: str) -> str:
    """日志/展示用：只留前缀与后四位，`sk-c705...6585`。"""
    key = (key or "").strip()
    if len(key) <= 10:
        return "***"
    return f"{key[:6]}...{key[-4:]}"
