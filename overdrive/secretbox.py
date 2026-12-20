"""Reversible secret box for super-admin password disclosure (stdlib only).

Why this exists
---------------
Customer accounts are verified with salted PBKDF2 hashes (iam.py).  The platform
operator also asked to be able to *show* a customer user's password to the
super admin (masked by default, revealed on explicit click, audited).  That is
only possible if a second, reversibly-encrypted copy is kept next to the hash.

Security contract
-----------------
* Only the **super admin** endpoint may decrypt; every reveal is written to the
  audit log (without the plaintext).
* The encryption key never lives in the database: it is a random 256-bit key in
  ``data/.secret.key`` (mode 0600) or the ``OVERDRIVE_SECRET_KEY`` env var
  (base64 of 32 bytes).  On a server, protect the data directory / env var.
* Construction: keystream = HMAC-SHA256(key, nonce || counter) (CTR style),
  ciphertext = plaintext XOR keystream, tag = HMAC-SHA256(mac_key, nonce || ct)
  with mac_key = HMAC-SHA256(key, b"mac").  Token = ``sb1:<nonce>.<ct>.<tag>``
  (urlsafe base64).  Tampered tokens fail the constant-time tag check.
* Losing the key only makes stored display copies unreadable; password login
  keeps working because the PBKDF2 hash is independent.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path

PREFIX = "sb1:"
ENV_KEY = "OVERDRIVE_SECRET_KEY"
_NONCE = 16
_BLOCK = 32


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def key_path_for(store_path: str | Path) -> Path:
    return Path(store_path).parent / ".secret.key"


def load_key(path: str | Path | None = None) -> bytes:
    """Return the 32-byte server key, generating the key file on first use."""
    env = os.environ.get(ENV_KEY, "").strip()
    if env:
        try:
            raw = _b64d(env)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"{ENV_KEY} 不是合法的 base64") from exc
        if len(raw) < 16:
            raise ValueError(f"{ENV_KEY} 至少需要 16 字节")
        return raw
    if path is None:
        raise ValueError("缺少密钥路径")
    p = Path(path)
    if p.is_file():
        text = p.read_text(encoding="utf-8").strip()
        if text:
            raw = _b64d(text)
            if len(raw) >= 16:
                return raw
    p.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_bytes(32)
    p.write_text(_b64e(key) + "\n", encoding="utf-8")
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return key


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(out[:length])


def _mac_key(key: bytes) -> bytes:
    return hmac.new(key, b"mac", hashlib.sha256).digest()


def encrypt(plain: str, key: bytes) -> str:
    if plain is None or plain == "":
        return ""
    data = str(plain).encode("utf-8")
    nonce = secrets.token_bytes(_NONCE)
    stream = _keystream(key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, stream))
    tag = hmac.new(_mac_key(key), nonce + ct, hashlib.sha256).digest()
    return f"{PREFIX}{_b64e(nonce)}.{_b64e(ct)}.{_b64e(tag)}"


def decrypt(token: str, key: bytes) -> str:
    if not token:
        return ""
    if not token.startswith(PREFIX):
        raise ValueError("不支持的密码存储格式")
    body = token[len(PREFIX):]
    parts = body.split(".")
    if len(parts) != 3:
        raise ValueError("密码存储格式损坏")
    try:
        nonce, ct, tag = (_b64d(x) for x in parts)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("密码存储编码损坏") from exc
    expected = hmac.new(_mac_key(key), nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(expected, tag):
        raise ValueError("密码存储校验失败（密钥不匹配或数据被改动）")
    stream = _keystream(key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, stream)).decode("utf-8")
