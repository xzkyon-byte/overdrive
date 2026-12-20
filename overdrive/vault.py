"""Local secret protection.

Windows: DPAPI (CryptProtectData/CryptUnprotectData) tied to the current user.
Non-Windows or DPAPI failure: base64 fallback with a clear scheme prefix so the
caller can warn that it is not encrypted at rest.
"""
from __future__ import annotations

import base64
import ctypes
import os
from ctypes import wintypes

DPAPI_PREFIX = "dpapi:"
B64_PREFIX = "b64:"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _dpapi_available() -> bool:
    return os.name == "nt" and hasattr(ctypes, "windll")


def protect(plain: str) -> str:
    """Encrypt a secret for storage on this machine. Returns prefixed token."""
    if not plain:
        return ""
    data = plain.encode("utf-8")
    if _dpapi_available():
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        blob_in, _buf = _blob(data)
        blob_out = _DataBlob()
        if crypt32.CryptProtectData(
            ctypes.byref(blob_in), "addesk", None, None, None, 0, ctypes.byref(blob_out)
        ):
            try:
                raw = ctypes.string_at(blob_out.pbData, blob_out.cbData)
                return DPAPI_PREFIX + base64.b64encode(raw).decode("ascii")
            finally:
                kernel32.LocalFree(blob_out.pbData)
            # pragma: no cover
    return B64_PREFIX + base64.urlsafe_b64encode(data).decode("ascii")


def unprotect(token: str) -> str:
    if not token:
        return ""
    if token.startswith(DPAPI_PREFIX):
        if not _dpapi_available():
            raise ValueError("DPAPI secret cannot be read on this platform")
        raw = base64.b64decode(token[len(DPAPI_PREFIX):])
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        blob_in, _buf = _blob(raw)
        blob_out = _DataBlob()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)
        ):
            raise ValueError("DPAPI decryption failed (different Windows user or machine?)")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData).decode("utf-8")
        finally:
            kernel32.LocalFree(blob_out.pbData)
    if token.startswith(B64_PREFIX):
        return base64.urlsafe_b64decode(token[len(B64_PREFIX):]).decode("utf-8")
    return token


def scheme(token: str) -> str:
    if token.startswith(DPAPI_PREFIX):
        return "dpapi"
    if token.startswith(B64_PREFIX):
        return "base64"
    return "plain"
