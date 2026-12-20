"""OAuth helpers for Meta (Facebook Login for Business).

Pure URL builders; nothing here is called at import time or performs network
requests on its own.
"""
from __future__ import annotations

import hashlib
import hmac
import urllib.parse

DEFAULT_SCOPES = (
    "ads_management",
    "ads_read",
    "business_management",
    "pages_show_list",
    "pages_read_engagement",
)


def appsecret_proof(access_token: str, app_secret: str) -> str:
    """HMAC-SHA256 hex digest required by App Secret Proof for server calls."""
    return hmac.new(app_secret.encode("utf-8"), access_token.encode("utf-8"), hashlib.sha256).hexdigest()


def oauth_dialog_url(app_id: str, redirect_uri: str, scopes: list[str] | None = None,
                     state: str = "", version: str = "v24.0") -> str:
    if not app_id or not redirect_uri:
        raise ValueError("app_id and redirect_uri are required")
    query = urllib.parse.urlencode({
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "state": state,
        "scope": ",".join(scopes or DEFAULT_SCOPES),
    })
    return f"https://www.facebook.com/{version}/dialog/oauth?{query}"
