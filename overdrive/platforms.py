"""Overseas ad-platform registry, channel credentials, multi-account pool.

OVERDRIVE is multi-channel *and* multi-account by design:

* A **platform / channel** (Meta, TikTok Ads, Google Ads, …) owns the shared
  connection credentials (access token, app secret, developer token, …).
* Under each channel you can add **N ad accounts** (e.g. several Facebook ad
  accounts or several TikTok advertisers).  A single creative can be pushed to
  several accounts at once from the creation page.

Design rules
------------
* Dry-run by default: nothing here sends a network request unless the caller
  explicitly asks for ``live=True`` on a platform whose adapter is ready.
* Secrets never leave the machine and are never echoed back.  Only "is it set"
  flags are returned; values live in the local vault.
* "Configured" is not the same as "connected": platforms whose API adapter is
  only a skeleton are reported as configured-with-pending-adapter.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from . import adapters
from .config import PLACEHOLDER_TOKENS

FB_ENV_NAMES = ["FB_ACCESS_TOKEN", "FB_APP_ID", "FB_APP_SECRET", "FB_API_BACKEND",
                "FB_AD_ACCOUNT_ID", "FB_PAGE_ID", "FB_API_VERSION"]


class PlatformError(ValueError):
    """Validation / lookup error surfaced to the console as HTTP 400."""


@dataclass
class PlatformContext:
    data_dir: Path
    config_path: Path
    get_settings: Callable[[], Any]
    read_vault: Callable[[], dict]
    write_vault: Callable[[dict], None]
    audit: Callable[..., None]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def _f(key: str, label: str, *, required: bool = False, secret: bool = False,
       placeholder: str = "", hint: str = "", pattern: str = "", default: str = "") -> dict[str, Any]:
    return {
        "key": key, "label": label, "type": "password" if secret else "text",
        "required": required, "secret": secret, "placeholder": placeholder,
        "hint": hint, "pattern": pattern, "default": default,
    }


def _a(key: str, label: str, *, required: bool = False, placeholder: str = "",
       hint: str = "", pattern: str = "") -> dict[str, Any]:
    return {
        "key": key, "label": label, "type": "text", "required": required,
        "secret": False, "placeholder": placeholder, "hint": hint,
        "pattern": pattern, "default": "",
    }


_PLATFORMS: list[dict[str, Any]] = [
    {
        "id": "facebook", "name": "Meta Ads", "short": "Meta", "vendor": "Facebook / Instagram",
        "mark": "M", "color": "#1877f2", "region": "全球 · 社交",
        "level": "ready", "level_label": "已接入 · 可投放",
        "summary": "Facebook / Instagram 广告：一个渠道令牌下可添加多个广告账户；支持多账户同时投放、素材上传、本地干跑与真实 Graph API 执行。",
        "account_label": "广告账户 ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("access_token", "访问令牌 Access Token", required=True, secret=True,
               placeholder="EAAG… 长期令牌",
               hint="Meta 长期令牌，需具备 ads_management、ads_read 权限；同一令牌可管理多个广告账户"),
            _f("app_id", "应用 App ID", placeholder="应用 ID（可选）", hint="创建应用时获取"),
            _f("app_secret", "应用 App Secret", secret=True,
               placeholder="可选，用于 appsecret_proof",
               hint="填写后所有 Graph 请求自动附带 appsecret_proof；加密保存"),
        ],
        "account_fields": [
            _a("account_id", "广告账户 ID", required=True, placeholder="act_1234567890",
               hint="8–20 位数字（可省略 act_ 前缀）；保存前会通过 Meta API 核验",
               pattern=r"^act_[0-9]{8,20}$"),
            _a("page_id", "主页编号 Page ID", placeholder="Facebook 主页 ID（可选）",
               hint="5–20 位数字；留空时可在创建页填写，填写后保存前会一并核验",
               pattern=r"^[0-9]{5,20}$"),
        ],
        "guide": [
            "在 Meta for Developers 创建应用，获取长期访问令牌（ads_management / ads_read 权限）。",
            "保存渠道令牌后，在账户列表点「添加账户」录入一个或多个广告账户（act_ 开头）与主页编号。",
            "校验通过后，在「创建广告」勾选多个账户即可用同一个素材一次性创建到多个账户。",
        ],
        "adapter_note": "已接入 Graph API（内置 REST，零依赖；可选官方 facebook-business SDK）",
        "portal": {"label": "Meta for Developers", "url": "https://developers.facebook.com/"},
    },
    {
        "id": "tiktok", "name": "TikTok Ads", "short": "TikTok", "vendor": "TikTok for Business",
        "mark": "T", "color": "#fe2c55", "region": "全球 · 短视频",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "TikTok 短视频广告：一个渠道令牌下可添加多个广告主账户；已预留凭据、账户池与报表结构，Marketing API 适配器待接入。",
        "account_label": "广告主 ID Advertiser ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("access_token", "长期访问令牌 Access Token", required=True, secret=True,
               placeholder="TikTok Marketing API 长期 Token",
               hint="在开发者后台授权后生成，加密保存；同一 Token 可管理多个广告主"),
            _f("app_id", "应用 App ID", placeholder="可选", hint="开发者应用标识"),
            _f("app_secret", "应用 App Secret", secret=True, placeholder="可选", hint="用于签名 / 刷新令牌"),
            _f("api_version", "API 版本", placeholder="v1.3", default="v1.3", hint="默认 v1.3"),
        ],
        "account_fields": [
            _a("advertiser_id", "广告主 ID Advertiser ID", required=True,
               placeholder="例如 7000000000000000000",
               hint="TikTok for Business 后台的广告主 ID（纯数字）", pattern=r"^\d{5,20}$"),
        ],
        "guide": [
            "在 TikTok for Business 开发者平台创建应用并申请 Marketing API 权限，保存渠道 Token。",
            "在账户列表添加一个或多个广告主 ID（Advertiser ID）。",
            "本地校验通过；适配器接入后，创建页可勾选多个 TikTok 广告主与其他渠道一起投放同一素材。",
        ],
        "adapter_note": "已接入 TikTok Business API v1.3：45 项创建参数校验 / API 载荷生成 + 广告主只读核验",
        "portal": {"label": "TikTok for Business Developers", "url": "https://business-api.tiktok.com/"},
    },
    {
        "id": "google", "name": "Google Ads", "short": "Google", "vendor": "Search / YouTube / Display / App",
        "mark": "G", "color": "#4285f4", "region": "全球 · 搜索与展示",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "Google Ads 搜索、YouTube、展示与应用广告：已预留渠道凭据、多个客户 ID 账户池与报表结构，API 适配器待接入。",
        "account_label": "客户 ID Customer ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("developer_token", "开发者令牌 Developer Token", required=True, secret=True,
               placeholder="来自 API Center", hint="在 Google Ads 账户 API Center 申请，加密保存"),
            _f("client_id", "OAuth Client ID", placeholder="可选", hint="Google Cloud OAuth 2.0 客户端"),
            _f("client_secret", "OAuth Client Secret", secret=True, placeholder="可选", hint="OAuth 客户端密钥"),
            _f("refresh_token", "OAuth Refresh Token", secret=True, placeholder="可选",
               hint="OAuth 授权后获取的刷新令牌，接入真实 API 时使用"),
        ],
        "account_fields": [
            _a("customer_id", "客户 ID Customer ID", required=True, placeholder="123-456-7890",
               hint="Google Ads 账户的 10 位客户 ID（可带横线）", pattern=r"^\d{3}-?\d{3}-?\d{4}$"),
            _a("login_customer_id", "经理账户 Login Customer ID", placeholder="可选，如 123-456-7890",
               hint="通过 MCC 经理账户投放时填写", pattern=r"^\d{3}-?\d{3}-?\d{4}$"),
        ],
        "guide": [
            "在 Google Ads API Center 申请开发者令牌，填写渠道凭据（OAuth 字段接入 API 时补齐）。",
            "在账户列表添加一个或多个客户 ID（Customer ID），可分别填写所属经理账户。",
            "本地校验通过；适配器接入后可在创建页勾选多个客户 ID 一起投放。",
        ],
        "adapter_note": "已接入 Google Ads API v19（REST）：44 项创建参数 / mutate 载荷 + 客户只读核验",
        "portal": {"label": "Google Ads API 文档", "url": "https://developers.google.com/google-ads/api/docs/start"},
    },
    {
        "id": "kwai", "name": "Kwai Ads", "short": "Kwai", "vendor": "Kwai for Business",
        "mark": "K", "color": "#ff5a1f", "region": "拉美 / 中东 · 短视频",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "快手海外版（Kwai）短视频广告：一个渠道令牌下可添加多个广告主 ID，API 适配器待接入。",
        "account_label": "广告主 ID Advertiser ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("access_token", "访问令牌 Access Token", required=True, secret=True,
               placeholder="Kwai Ads API Token", hint="加密保存"),
            _f("app_id", "应用 App ID", placeholder="可选", hint="开发者应用标识"),
            _f("app_secret", "应用 App Secret", secret=True, placeholder="可选", hint="应用密钥"),
        ],
        "account_fields": [
            _a("advertiser_id", "广告主 ID", required=True, placeholder="例如 1234567890",
               hint="Kwai for Business 后台的广告主 ID", pattern=r"^\d{5,20}$"),
        ],
        "guide": [
            "在 Kwai for Business 开发者后台创建应用并获取访问令牌，填写渠道凭据。",
            "在账户列表添加一个或多个广告主 ID。",
            "本地校验通过；适配器接入后可在创建页多选账户一起投放。",
        ],
        "adapter_note": "已接入 Kwai 开放平台 v2：36 项创建参数 / 计划-广告组-创意载荷 + 格式与凭据校验",
        "portal": {"label": "Kwai for Business", "url": "https://kwai.com/business/"},
    },
    {
        "id": "taboola", "name": "Taboola", "short": "Taboola", "vendor": "Taboola Ads",
        "mark": "T", "color": "#1f6feb", "region": "北美 / 欧洲 · 原生内容",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "Taboola 原生信息流广告：渠道凭据 + 多个账户 ID，已预留账户池与本地校验，Backstage API 适配器待接入。",
        "account_label": "账户 ID Account ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("client_id", "Client ID", required=True, placeholder="API Client ID", hint="Taboola API 接入凭据"),
            _f("client_secret", "Client Secret", required=True, secret=True,
               placeholder="API Client Secret", hint="加密保存"),
        ],
        "account_fields": [
            _a("account_id", "账户 ID Account ID", required=True, placeholder="Taboola 账户 ID",
               hint="Taboola Backstage 中的字母数字账户 ID（account_id）",
               pattern=r"^[A-Za-z0-9._-]{2,64}$"),
        ],
        "guide": [
            "在 Taboola Backstage 申请 API 访问并获取 Client ID / Client Secret。",
            "在账户列表添加一个或多个 Taboola 账户 ID。",
            "本地校验通过；适配器接入后可在创建页多选账户一起投放。",
        ],
        "adapter_note": "已接入 Taboola Backstage API 1.0：24 项创建参数 / 系列与 Item 载荷 + OAuth 账户核验",
        "portal": {"label": "Taboola", "url": "https://www.taboola.com/"},
    },
    {
        "id": "outbrain", "name": "Outbrain", "short": "Outbrain", "vendor": "Outbrain Amplify",
        "mark": "O", "color": "#f97316", "region": "欧美 · 原生内容",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "Outbrain 原生内容推荐广告：渠道令牌 + 多个账户 ID，已预留账户池与本地校验，Amplify API 适配器待接入。",
        "account_label": "账户 ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("access_token", "访问令牌 Access Token", required=True, secret=True,
               placeholder="Outbrain API Token", hint="加密保存"),
            _f("app_id", "应用 ID", placeholder="可选", hint="开发者应用标识"),
        ],
        "account_fields": [
            _a("account_id", "账户 ID", required=True, placeholder="Outbrain 账户 ID",
               hint="Amplify Marketer ID（字母数字串）", pattern=r"^[A-Za-z0-9._-]{2,64}$"),
        ],
        "guide": [
            "在 Outbrain Amplify 后台申请 API 访问令牌，填写渠道凭据。",
            "在账户列表添加一个或多个账户 ID。",
            "本地校验通过；适配器接入后可在创建页多选账户一起投放。",
        ],
        "adapter_note": "已接入 Outbrain Amplify API v0.1：24 项创建参数 / 预算-系列-推广链接载荷 + 账户核验",
        "portal": {"label": "Outbrain", "url": "https://www.outbrain.com/"},
    },
    {
        "id": "microsoft", "name": "Microsoft Ads", "short": "Bing", "vendor": "Microsoft Advertising (Bing)",
        "mark": "B", "color": "#00a4ef", "region": "全球 · 搜索",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "微软 Bing 搜索广告：渠道开发者令牌 + 多个账户（账户 ID / 客户 ID），Bing Ads API 适配器待接入。",
        "account_label": "账户 ID Account ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("developer_token", "开发者令牌 Developer Token", required=True, secret=True,
               placeholder="Developer Token", hint="在 Developer Portal 获取，加密保存"),
            _f("client_id", "OAuth Client ID", placeholder="可选", hint="Azure AD 应用 ID"),
            _f("client_secret", "OAuth Client Secret", secret=True, placeholder="Azure 应用客户端密钥",
               hint="用于 refresh_token 换取 access_token，加密保存"),
            _f("refresh_token", "OAuth Refresh Token", secret=True, placeholder="可选",
               hint="OAuth 授权后生成，接入 API 时使用"),
            _f("tenant", "租户 Tenant", placeholder="common", hint="默认 common；单租户应用可填租户 ID"),
        ],
        "account_fields": [
            _a("account_id", "账户 ID", required=True, placeholder="Microsoft Advertising 账户 ID",
               hint="广告账户标识"),
            _a("customer_id", "客户 ID Customer ID", required=True, placeholder="客户 / 经理账户 ID",
               hint="CustomerId，用于 API 调用头"),
        ],
        "guide": [
            "在 Microsoft Advertising Developer Portal 获取 Developer Token，填写渠道凭据。",
            "在账户列表添加账户 ID 与对应客户 ID（可添加多个）。",
            "本地校验通过；适配器接入后可在创建页多选账户一起投放。",
        ],
        "adapter_note": "已接入 Microsoft Advertising API v13（REST）：32 项创建参数 / 系列-广告组-广告载荷 + OAuth 账户核验",
        "portal": {"label": "Microsoft Advertising Developer", "url": "https://developers.ads.microsoft.com/"},
    },
    {
        "id": "apple", "name": "Apple Search Ads", "short": "ASA", "vendor": "Apple Search Ads",
        "mark": "A", "color": "#8e8e93", "region": "全球 · 应用商店",
        "level": "ready", "level_label": "已接入 · 可干跑创建",
        "summary": "Apple Search Ads 应用商店搜索广告：渠道 API 凭据 + 多个组织（Org ID）账户池，ASA API 适配器待接入。",
        "account_label": "组织 ID Org ID",
        "capabilities": ["创建广告", "素材上传", "报表同步", "规则巡检"],
        "fields": [
            _f("client_id", "API Client ID", required=True, placeholder="例如 SEARCHADS.xxxx",
               hint="在 API 账户中创建的客户端 ID"),
            _f("client_secret", "API Client Secret", required=True, secret=True,
               placeholder="ES256 JWT / 客户端密钥", hint="Apple 生成的 client_secret（JWT），加密保存"),
            _f("key_id", "密钥 ID Key ID", placeholder="可选", hint="生成客户端密钥时的 Key ID"),
            _f("api_version", "API 版本", placeholder="v5", default="v5", hint="默认 v5"),
        ],
        "account_fields": [
            _a("org_id", "组织 ID Org ID", required=True, placeholder="例如 1234567",
               hint="Apple Search Ads 账户的组织 ID", pattern=r"^\d{4,12}$"),
        ],
        "guide": [
            "在 Apple Search Ads 后台 API 设置中创建 API 凭据，填写渠道凭据。",
            "在账户列表添加一个或多个组织 ID（Org ID）。",
            "本地校验通过；适配器接入后可在创建页多选账户一起投放。",
        ],
        "adapter_note": "已接入 Apple Search Ads API v5：31 项创建参数 / 系列-广告组-广告载荷 + 组织 ACL 核验",
        "portal": {"label": "Apple Search Ads", "url": "https://searchads.apple.com/"},
    },
]

_BY_ID = {p["id"]: p for p in _PLATFORMS}

STATUS_LABELS = {
    "connected": "已连接 · 可投放",
    "configured": "已配置 · 适配器待接入",
    "unconfigured": "未配置",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def registry() -> list[dict[str, Any]]:
    """Public catalog without secrets or per-user state."""
    out = []
    for p in _PLATFORMS:
        item = {k: v for k, v in p.items() if k not in ("fields", "account_fields")}
        item["fields"] = [dict(f) for f in p["fields"]]
        item["account_fields"] = [dict(f) for f in p["account_fields"]]
        out.append(item)
    return out


def platform_label(pid: str) -> str:
    p = _BY_ID.get(pid)
    return p["short"] if p else pid


def _store_path(ctx: PlatformContext) -> Path:
    return Path(ctx.data_dir) / "platforms.json"


def _load_store(ctx: PlatformContext) -> dict[str, Any]:
    p = _store_path(ctx)
    if not p.is_file():
        return {"platforms": {}}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"platforms": {}}
    if not isinstance(raw, dict) or not isinstance(raw.get("platforms"), dict):
        return {"platforms": {}}
    return raw


def _save_store(ctx: PlatformContext, data: dict[str, Any]) -> None:
    p = _store_path(ctx)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _secret_vault_key(pid: str, key: str) -> str:
    # Meta keeps the historical plain keys so existing config/doctor keep working.
    return key if pid == "facebook" else f"{pid}.{key}"


def _facebook_secret_source(field: str, vault_data: dict[str, Any]) -> str:
    env_name = {"access_token": "FB_ACCESS_TOKEN", "app_secret": "FB_APP_SECRET"}.get(field)
    if env_name and os.environ.get(env_name):
        return "env"
    if vault_data.get(field):
        return "vault"
    return ""


# ---------------------------------------------------------------------------
# Accounts (multi-account pool under one channel)
# ---------------------------------------------------------------------------

def _resolve_accounts(desc: dict[str, Any], saved: dict[str, Any], settings: Any) -> list[dict[str, Any]]:
    """Return normalized accounts for a channel, migrating legacy single fields."""
    raw = saved.get("accounts")
    out: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            fields: dict[str, str] = {}
            for f in desc["account_fields"]:
                val = str((item.get("fields") or {}).get(f["key"]) or "").strip()
                if desc["id"] == "facebook" and f["key"] == "account_id" and val and not val.startswith("act_"):
                    val = f"act_{val}"
                fields[f["key"]] = val
            out.append({
                "id": str(item.get("id") or uuid.uuid4().hex[:8]),
                "name": str(item.get("name") or "未命名账户"),
                "fields": fields,
                "default": bool(item.get("default")),
                "created_at": str(item.get("created_at") or ""),
                "tenant_id": int(item.get("tenant_id") or 0),
                "legacy": False,
            })
    else:
        # Legacy single-account data (config.json for Meta, flat fields for others)
        if desc["id"] == "facebook":
            acc = str(getattr(settings, "account_id", "") or "").strip()
            page = str(getattr(settings, "page_id", "") or "").strip()
            if re.fullmatch(r"act_[0-9A-Za-z_]+", acc) and not re.fullmatch(r"act_0+", acc):
                out.append({
                    "id": "legacy-facebook", "name": "默认账户",
                    "fields": {"account_id": acc,
                               "page_id": "" if re.fullmatch(r"0+", page) else page},
                    "default": True, "created_at": "", "legacy": True,
                })
        else:
            fields = {f["key"]: str(saved.get(f["key"]) or "").strip() for f in desc["account_fields"]}
            required_ok = all(fields[f["key"]] for f in desc["account_fields"] if f["required"])
            if any(fields.values()) and required_ok:
                out.append({"id": "legacy-" + desc["id"], "name": "默认账户", "fields": fields,
                            "default": True, "created_at": "", "legacy": True})
    if out:
        if not any(a["default"] for a in out):
            out[0]["default"] = True
        first_key = desc["account_fields"][0]["key"]
        for a in out:
            a["primary"] = a["fields"].get(first_key, "")
    return out


def _materialize_accounts(ctx: PlatformContext, desc: dict[str, Any],
                          store: dict[str, Any], settings: Any) -> dict[str, Any]:
    """Turn legacy / implicit accounts into an explicit persisted accounts list."""
    platforms_store = store.setdefault("platforms", {})
    entry = dict(platforms_store.get(desc["id"]) or {})
    accounts = _resolve_accounts(desc, entry, settings)
    entry["accounts"] = [{k: v for k, v in a.items()
                          if k in ("id", "name", "fields", "default", "created_at", "tenant_id")}
                         for a in accounts]
    platforms_store[desc["id"]] = entry
    return entry


def _sync_facebook_config(ctx: PlatformContext, accounts: list[dict[str, Any]]) -> None:
    """Keep legacy config.json account_id/page_id in sync with the default Meta account."""
    config_path = Path(ctx.config_path)
    current: dict[str, Any] = {}
    if config_path.is_file():
        try:
            current = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            current = {}
    if not isinstance(current, dict):
        current = {}
    default = next((a for a in accounts if a.get("default")), accounts[0] if accounts else None)
    current["account_id"] = (default["fields"].get("account_id") or "") if default else ""
    current["page_id"] = (default["fields"].get("page_id") or "") if default else ""
    config_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")


def _validate_value(desc: dict[str, Any], field: dict[str, Any], raw: Any,
                    *, required: bool = False) -> str:
    val = str("" if raw is None else raw).strip()
    if len(val) > 512:
        raise PlatformError(f"「{field['label']}」内容过长（最多 512 字符）")
    if not val:
        if required:
            raise PlatformError(f"「{field['label']}」必填")
        return ""
    if desc["id"] == "facebook" and field["key"] == "account_id" and not val.startswith("act_"):
        val = f"act_{val}"
    pattern = field.get("pattern") or ""
    if pattern and not re.fullmatch(pattern, val):
        tip = field.get("hint") or field.get("placeholder") or "格式不正确"
        raise PlatformError(f"「{field['label']}」格式不正确：{tip}")
    return val


def _validate_account_fields(desc: dict[str, Any], payload: dict[str, Any],
                             *, existing_fields: dict[str, str] | None = None) -> dict[str, str]:
    fields = dict(existing_fields or {})
    for f in desc["account_fields"]:
        key = f["key"]
        if existing_fields is not None and key not in payload:
            continue
        fields[key] = _validate_value(desc, f, payload.get(key), required=False)
    out = {f["key"]: fields.get(f["key"], "") for f in desc["account_fields"]}
    for f in desc["account_fields"]:
        if f["required"] and not out.get(f["key"]):
            raise PlatformError(f"「{f['label']}」必填")
    return out


def _list_summary(ctx: PlatformContext) -> dict[str, Any]:
    return list_platforms(ctx)["summary"]


# ---------------------------------------------------------------------------
# State computation
# ---------------------------------------------------------------------------

def _platform_state(ctx: PlatformContext, desc: dict[str, Any], store: dict[str, Any],
                    vault_data: dict[str, Any], settings: Any) -> dict[str, Any]:
    pid = desc["id"]
    fields_out: list[dict[str, Any]] = []
    values: dict[str, Any] = {}
    secrets_state: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    required_total = 0
    required_set = 0
    cred_set = 0
    secret_total = 0
    secret_set = 0
    cred_any = False

    saved = (store.get("platforms") or {}).get(pid) or {}
    if pid == "facebook":
        fb_values = {"app_id": getattr(settings, "app_id", "") or ""}
        fb_secrets = {
            "access_token": getattr(settings, "access_token", "") not in PLACEHOLDER_TOKENS,
            "app_secret": getattr(settings, "app_secret", "") not in PLACEHOLDER_TOKENS,
        }
    else:
        fb_values = {}
        fb_secrets = {}

    for f in desc["fields"]:
        key = f["key"]
        entry = {k: v for k, v in f.items()}
        if f["secret"]:
            secret_total += 1
            if pid == "facebook":
                is_set = bool(fb_secrets.get(key))
                source = _facebook_secret_source(key, vault_data) if is_set else ""
            else:
                is_set = bool(vault_data.get(_secret_vault_key(pid, key)))
                source = "vault" if is_set else ""
            entry["set"] = is_set
            entry["source"] = source
            entry["value"] = ""
            entry["default"] = ""
            secrets_state[key] = {"set": is_set, "source": source}
            if is_set:
                secret_set += 1
                cred_set += 1
                cred_any = True
        else:
            val = str(fb_values.get(key) or "") if pid == "facebook" else str(saved.get(key) or "")
            entry["set"] = bool(val)
            entry["source"] = "config" if (pid == "facebook" and val) else ("saved" if val else "")
            entry["value"] = val
            values[key] = val
            if val:
                cred_set += 1
                cred_any = True
        if f["required"]:
            required_total += 1
            if entry["set"]:
                required_set += 1
            else:
                missing.append(f["label"])
        fields_out.append(entry)

    accounts = _resolve_accounts(desc, saved, settings)
    accounts_count = len(accounts)
    creds_ok = required_set == required_total and required_total > 0
    if accounts_count == 0:
        missing.append("投放账户")

    adapter_ready = desc["level"] == "ready"
    live_execution = bool(adapter_ready and pid == "facebook")
    any_filled = cred_any or accounts_count > 0
    if not any_filled:
        status, status_label = "unconfigured", STATUS_LABELS["unconfigured"]
    elif not creds_ok:
        status, status_label = "partial", "待配置凭据"
    elif accounts_count == 0:
        status, status_label = "partial", "待添加账户"
    elif adapter_ready:
        status = "connected"
        status_label = STATUS_LABELS["connected"] if live_execution else "已连接 · 可干跑创建"
    else:
        status, status_label = "configured", STATUS_LABELS["configured"]

    configured = bool(creds_ok and accounts_count > 0)
    live_ready = bool(adapter_ready and configured and live_execution)
    env_overrides = [n for n in FB_ENV_NAMES if os.environ.get(n)] if pid == "facebook" else []
    default_account = next((a for a in accounts if a.get("default")), accounts[0] if accounts else None)

    return {
        "id": pid,
        "name": desc["name"],
        "short": desc["short"],
        "vendor": desc["vendor"],
        "mark": desc["mark"],
        "color": desc["color"],
        "region": desc["region"],
        "level": desc["level"],
        "level_label": desc["level_label"],
        "adapter_ready": adapter_ready,
        "live_execution": live_execution,
        "dry_run_ready": adapter_ready,
        "adapter_info": adapters.summary(pid) if pid in adapters.PLATFORM_IDS else None,
        "summary": desc["summary"],
        "account_label": desc["account_label"],
        "capabilities": [{"name": c, "ready": adapter_ready} for c in desc["capabilities"]],
        "fields": fields_out,
        "values": values,
        "secrets": secrets_state,
        "account_fields": [dict(f) for f in desc["account_fields"]],
        "accounts": accounts,
        "accounts_count": accounts_count,
        "default_account": default_account,
        "status": status,
        "status_label": status_label,
        "missing": missing,
        "required_total": required_total,
        "required_set": required_set,
        "cred_set": cred_set,
        "cred_total": len(desc["fields"]),
        "secret_total": secret_total,
        "secret_set": secret_set,
        "configured": configured,
        "credentials_ok": creds_ok,
        "live_ready": live_ready,
        "env_overrides": env_overrides,
        "guide": list(desc["guide"]),
        "adapter_note": desc["adapter_note"],
        "portal": dict(desc["portal"]),
        "updated_at": saved.get("updated_at") or "",
    }


def list_platforms(ctx: PlatformContext) -> dict[str, Any]:
    settings = ctx.get_settings()
    vault_data = ctx.read_vault()
    store = _load_store(ctx)
    items = [_platform_state(ctx, p, store, vault_data, settings) for p in _PLATFORMS]
    summary = {
        "total": len(items),
        "adapter_ready": sum(1 for i in items if i["adapter_ready"]),
        "live_execution_ready": sum(1 for i in items if i.get("live_execution")),
        "settings_total": sum((i.get("adapter_info") or {}).get("settings_count", 0) for i in items),
        "connected": sum(1 for i in items if i["status"] == "connected"),
        "configured": sum(1 for i in items if i["status"] in ("connected", "configured")),
        "partial": sum(1 for i in items if i["status"] == "partial"),
        "unconfigured": sum(1 for i in items if i["status"] == "unconfigured"),
        "accounts_total": sum(i["accounts_count"] for i in items),
        "accounts_by_platform": {i["id"]: i["accounts_count"] for i in items if i["accounts_count"]},
        "live_ready": [i["id"] for i in items if i["live_ready"]],
    }
    return {"platforms": items, "summary": summary, "store": str(_store_path(ctx))}


def get_platform(ctx: PlatformContext, pid: str) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    settings = ctx.get_settings()
    vault_data = ctx.read_vault()
    store = _load_store(ctx)
    return _platform_state(ctx, desc, store, vault_data, settings)


# ---------------------------------------------------------------------------
# Save channel credentials
# ---------------------------------------------------------------------------

def save_platform(ctx: PlatformContext, pid: str, payload: dict[str, Any]) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    if not isinstance(payload, dict):
        raise PlatformError("请求内容必须是对象")

    field_by_key = {f["key"]: f for f in desc["fields"]}
    submitted: list[str] = []
    secrets_saved: list[str] = []
    clean: dict[str, str] = {}
    for key, field in field_by_key.items():
        if key not in payload:
            continue
        val = _validate_value(desc, field, payload.get(key), required=False)
        if field["secret"]:
            if val:  # blank password keeps the stored secret
                clean[key] = val
                secrets_saved.append(key)
        else:
            clean[key] = val
            submitted.append(key)

    existing_vault = ctx.read_vault()
    vault_data = dict(existing_vault)
    now = _now()

    if pid == "facebook":
        config_path = Path(ctx.config_path)
        current: dict[str, Any] = {}
        if config_path.is_file():
            try:
                current = json.loads(config_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                current = {}
        if not isinstance(current, dict):
            current = {}
        if "app_id" in clean:
            current["app_id"] = clean["app_id"]
        for key in ("access_token", "app_secret"):
            if key in clean:
                vault_data[key] = clean[key]
                if key == "access_token":
                    current["access_token"] = ""
                if key == "app_secret":
                    current.pop("app_secret", None)
        if clean:
            config_path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        store = _load_store(ctx)
        entry = dict((store.get("platforms") or {}).get(pid) or {})
        for key, field in field_by_key.items():
            if field["secret"]:
                if key in clean:
                    vault_data[_secret_vault_key(pid, key)] = clean[key]
            elif key in clean:
                if clean[key]:
                    entry[key] = clean[key]
                else:
                    entry.pop(key, None)
        entry["updated_at"] = now
        store.setdefault("platforms", {})[pid] = entry
        _save_store(ctx, store)

    if secrets_saved:
        ctx.write_vault(vault_data)

    ctx.audit("platform_save", "platform", pid, {
        "fields": submitted, "secrets": secrets_saved, "pid": pid,
        **({"note": "Meta 渠道令牌沿用 config.json / 保险库，与设置页互通"} if pid == "facebook" else {}),
    })
    state = get_platform(ctx, pid)
    state["saved"] = True
    return state


# ---------------------------------------------------------------------------
# Account pool operations (N accounts per channel)
# ---------------------------------------------------------------------------

_ACCOUNT_STATUS_LABELS = {
    1: "正常（ACTIVE）", 2: "已禁用（DISABLED）", 3: "未结算（UNSETTLED）",
    7: "风险审核中（PENDING_RISK_REVIEW）", 8: "待结算（PENDING_SETTLEMENT）",
    9: "宽限期内（IN_GRACE_PERIOD）", 100: "待关闭（PENDING_CLOSURE）",
    101: "已关闭（CLOSED）", 201: "任一活跃（ANY_ACTIVE）", 202: "任一关闭（ANY_CLOSED）",
}
_USABLE_STATUSES_BLOCKED = {2, 100, 101}


def _meta_error_detail(exc: Exception, what: str) -> str:
    code = getattr(exc, "code", None)
    text = str(exc) or "未知错误"
    low = text.lower()
    if code == 190 or "access token" in low or "令牌" in text or "会话" in text:
        return f"访问令牌无效或已过期（{text[:160]}）"
    if code in (100, 803) or "does not exist" in low or "unsupported get request" in low or "不存在" in text:
        return f"{what}编号不存在，或当前令牌无权访问该{what}（{text[:160]}）"
    if code in (10, 200):
        return f"令牌缺少读取权限（{text[:160]}）"
    return text[:220]


def _meta_object_not_found(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    text = str(exc)
    low = text.lower()
    if code == 803:
        return True
    if "does not exist" in low or "unsupported get request" in low or "不存在" in text:
        return True
    if code == 100 and any(k in low for k in ("nonexisting", "invalid", "unknown", "missing", "param")):
        return True
    return False


def _verify_meta_fields(settings: Any, fields: dict[str, str]) -> dict[str, Any]:
    """Live read-only self-check for a Meta ad account (and optional Page).

    Never writes anything. Returns {"ok", "checks", "message", ...}; any API failure,
    missing token, disabled account or nonexistent Page makes ok=False so callers can
    refuse to save the account.
    """
    account_id = str(fields.get("account_id") or "")
    page_id = str(fields.get("page_id") or "")
    checks: list[dict[str, Any]] = []
    base: dict[str, Any] = {"live_called": False, "primary": account_id, "fields": fields}
    token = str(getattr(settings, "access_token", "") or "")
    if token in PLACEHOLDER_TOKENS:
        checks.append({"key": "meta_api", "label": "Meta API 核验", "ok": False, "skipped": False,
                       "detail": "尚未配置 Meta 访问令牌，无法核验账户是否存在；请先在「配置凭据」保存令牌"})
        return {**base, "ok": False, "checks": checks, "need_credentials": True,
                "message": "自检未通过：Meta 访问令牌尚未配置，未保存账户。请先保存渠道访问令牌后再添加"}
    try:
        from .client import GraphAPIError, make_client
        client = make_client(settings, live=True)
    except Exception as exc:
        checks.append({"key": "meta_api", "label": "Meta API 核验", "ok": False, "skipped": False,
                       "detail": str(exc)[:240]})
        return {**base, "ok": False, "checks": checks,
                "message": "自检未通过：无法初始化 Meta 客户端——" + str(exc)[:160]}
    try:
        info = client.get_ad_account(account_id)
    except GraphAPIError as exc:
        detail = _meta_error_detail(exc, "广告账户")
        checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": False, "skipped": False,
                       "detail": detail})
        return {**base, "ok": False, "live_called": True, "checks": checks,
                "message": f"自检未通过：广告账户 {account_id} 未通过 Meta API 核验——{detail}"}
    except Exception as exc:
        detail = "网络请求失败：" + str(exc)[:200]
        checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": False, "skipped": False,
                       "detail": detail})
        return {**base, "ok": False, "live_called": True, "checks": checks,
                "message": "自检未通过：" + detail}
    if not isinstance(info, dict) or info.get("dry_run"):
        checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": False, "skipped": False,
                       "detail": "Meta 返回了非预期的响应，无法确认账户"})
        return {**base, "ok": False, "live_called": True, "checks": checks,
                "message": "自检未通过：Meta 未返回有效的账户信息"}
    returned_id = str(info.get("id") or "")
    if returned_id and returned_id != account_id:
        detail = f"Meta 返回的账户编号不一致（返回 {returned_id}，期望 {account_id}）"
        checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": False, "skipped": False,
                       "detail": detail})
        return {**base, "ok": False, "live_called": True, "checks": checks,
                "message": "自检未通过：" + detail}
    raw_status = info.get("account_status")
    try:
        status_int: int | None = int(raw_status)
    except (TypeError, ValueError):
        status_int = None
    status_label = _ACCOUNT_STATUS_LABELS.get(status_int, str(raw_status) if raw_status is not None else "未知")
    account_name = str(info.get("name") or "")
    detail = f"账户存在且当前令牌可访问：{account_name or '（未返回名称）'}（{account_id}）· 状态 {status_label}"
    if info.get("currency"):
        detail += f" · 币种 {info['currency']}"
    if status_int in _USABLE_STATUSES_BLOCKED:
        checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": False, "skipped": False,
                       "detail": detail + " · 账户已停用/待关闭，不能用于投放"})
        return {**base, "ok": False, "live_called": True, "checks": checks,
                "account": {"id": account_id, "name": account_name, "account_status": status_int,
                            "status_label": status_label},
                "message": f"自检未通过：广告账户 {account_id} 状态为「{status_label}」，无法用于投放"}
    checks.append({"key": "meta_api", "label": "Meta 广告账户核验", "ok": True, "skipped": False,
                   "detail": detail})
    page_verified = False
    if page_id:
        try:
            page = client.get_object(page_id, fields="id,name")
            if isinstance(page, dict) and page.get("id") and str(page.get("id")) != page_id:
                raise GraphAPIError(f"Meta 返回的主页编号不一致：{page.get('id')}")
            pname = str((page or {}).get("name") or "") if isinstance(page, dict) else ""
            checks.append({"key": "page", "label": "主页编号核验", "ok": True, "skipped": False,
                           "detail": f"主页存在且可访问：{pname or '（未返回名称）'}（{page_id}）"})
            page_verified = True
        except Exception as exc:
            if isinstance(exc, GraphAPIError):
                if _meta_object_not_found(exc):
                    detail = f"主页 {page_id} 不存在或无法访问——{_meta_error_detail(exc, '主页')}"
                    checks.append({"key": "page", "label": "主页编号核验", "ok": False, "skipped": False,
                                   "detail": detail})
                    return {**base, "ok": False, "live_called": True, "checks": checks,
                            "message": f"自检未通过：主页编号 {page_id} 校验失败——{detail}"}
                checks.append({"key": "page", "label": "主页编号核验", "ok": True, "skipped": True,
                               "detail": f"未能核验主页（{str(exc)[:120]}）；不阻止保存，可稍后编辑修正"})
            else:
                checks.append({"key": "page", "label": "主页编号核验", "ok": True, "skipped": True,
                               "detail": f"未能核验主页（{str(exc)[:120]}）；不阻止保存，可稍后编辑修正"})
    account_meta = {"id": account_id, "name": account_name, "account_status": status_int,
                    "status_label": status_label}
    msg = f"自检通过：{detail}"
    if page_verified:
        msg += f" · 主页 {page_id} 已核验"
    return {**base, "ok": True, "live_called": True, "checks": checks, "account": account_meta,
            "message": msg}


def _adapter_creds(ctx: PlatformContext, desc: dict[str, Any]) -> dict[str, str]:
    """Collect channel credentials (vault secrets + saved non-secret values)."""
    pid = desc["id"]
    vault_data = ctx.read_vault()
    store = _load_store(ctx)
    entry = (store.get("platforms") or {}).get(pid) or {}
    creds: dict[str, str] = {}
    for f in desc["fields"]:
        key = f["key"]
        if f["secret"]:
            creds[key] = str(vault_data.get(_secret_vault_key(pid, key)) or "")
        else:
            creds[key] = str(entry.get(key) or f.get("default") or "")
    return creds


def _verify_adapter_fields(ctx: PlatformContext, desc: dict[str, Any],
                           fields: dict[str, str]) -> dict[str, Any]:
    creds = _adapter_creds(ctx, desc)
    res = adapters.probe_account(desc["id"], creds, fields)
    res.setdefault("primary", str(fields.get(desc["account_fields"][0]["key"]) or ""))
    res.setdefault("fields", fields)
    return res


def _verify_fields(ctx: PlatformContext, desc: dict[str, Any], settings: Any,
                   fields: dict[str, str]) -> dict[str, Any]:
    if desc["id"] == "facebook":
        return _verify_meta_fields(settings, fields)
    return _verify_adapter_fields(ctx, desc, fields)


def check_account(ctx: PlatformContext, pid: str, payload: dict[str, Any], *,
                  aid: str | None = None) -> dict[str, Any]:
    """Read-only self-check for an account about to be added/edited. Never saves."""
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    if not isinstance(payload, dict):
        raise PlatformError("请求内容必须是对象")
    settings = ctx.get_settings()
    existing_fields = None
    if aid:
        store = _load_store(ctx)
        entry = _materialize_accounts(ctx, desc, store, settings)
        cur = next((a for a in entry["accounts"] if a["id"] == aid), None)
        if not cur:
            raise PlatformError("账户不存在")
        existing_fields = cur.get("fields") or {}
    try:
        fields = _validate_account_fields(desc, payload, existing_fields=existing_fields)
    except PlatformError as exc:
        return {"ok": False, "live_called": False, "adapter_ready": desc["level"] == "ready",
                "platform": pid, "checks": [{"key": "format", "label": "字段格式自检", "ok": False,
                                            "skipped": False, "detail": str(exc)}],
                "message": "自检未通过：字段格式不正确，未保存账户"}
    primary = str(fields.get(desc["account_fields"][0]["key"]) or "")
    checks = [{"key": "format", "label": "字段格式自检", "ok": True, "skipped": False,
               "detail": "账户字段格式正确 · " + "、".join(
                   f"{f['label']} {fields.get(f['key']) or '（未填）'}" for f in desc["account_fields"])}]
    if desc["id"] != "facebook":
        verified = _verify_adapter_fields(ctx, desc, fields)
        verified.update({"adapter_ready": True, "platform": pid, "primary": primary,
                         "fields": fields, "checks": checks + verified.get("checks", [])})
        return verified
    verified = _verify_meta_fields(settings, fields)
    verified.update({"adapter_ready": True, "platform": pid, "checks": checks + verified.get("checks", [])})
    return verified



def add_account(ctx: PlatformContext, pid: str, payload: dict[str, Any]) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    if not isinstance(payload, dict):
        raise PlatformError("请求内容必须是对象")
    settings = ctx.get_settings()
    store = _load_store(ctx)
    entry = _materialize_accounts(ctx, desc, store, settings)
    accounts = entry["accounts"]
    fields = _validate_account_fields(desc, payload)
    first_key = desc["account_fields"][0]["key"]
    primary = fields[first_key]
    dup = next((a for a in accounts if str((a.get("fields") or {}).get(first_key) or "") == primary), None)
    if dup:
        raise PlatformError(f"该账户已存在：{dup.get('name')}（{primary}）")
    name = str(payload.get("name") or "").strip() or f"账户 {len(accounts) + 1}"
    if len(name) > 64:
        raise PlatformError("账户昵称过长（最多 64 字符）")
    if bool(payload.get("verify")):
        verified = _verify_fields(ctx, desc, settings, fields)
        if not verified.get("ok"):
            raise PlatformError(verified.get("message") or "账户自检未通过，未保存")
    want_default = bool(payload.get("default")) or not accounts
    if want_default:
        for a in accounts:
            a["default"] = False
    account = {"id": uuid.uuid4().hex[:8], "name": name, "fields": fields,
               "default": want_default, "created_at": _now(),
               "tenant_id": int(payload.get("tenant_id") or 0)}
    accounts.append(account)
    _save_store(ctx, store)
    if pid == "facebook":
        _sync_facebook_config(ctx, accounts)
    ctx.audit("platform_account_add", "platform", pid,
              {"account_id": account["id"], "name": name, "primary": primary, "default": want_default})
    state = get_platform(ctx, pid)
    pub = next((a for a in state["accounts"] if a["id"] == account["id"]), account)
    return {"account": pub, "platform": state}


def update_account(ctx: PlatformContext, pid: str, aid: str, payload: dict[str, Any]) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    if not isinstance(payload, dict):
        raise PlatformError("请求内容必须是对象")
    settings = ctx.get_settings()
    store = _load_store(ctx)
    entry = _materialize_accounts(ctx, desc, store, settings)
    accounts = entry["accounts"]
    idx = next((i for i, a in enumerate(accounts) if a["id"] == aid), -1)
    if idx < 0:
        raise PlatformError("账户不存在")
    cur = accounts[idx]
    fields = _validate_account_fields(desc, payload, existing_fields=cur["fields"])
    first_key = desc["account_fields"][0]["key"]
    primary = fields[first_key]
    if any(i != idx and str((a.get("fields") or {}).get(first_key) or "") == primary
           for i, a in enumerate(accounts)):
        raise PlatformError(f"该账户已存在：{primary}")
    name = payload.get("name")
    name = cur["name"] if name is None or str(name).strip() == "" else str(name).strip()
    if len(name) > 64:
        raise PlatformError("账户昵称过长（最多 64 字符）")
    if bool(payload.get("verify")) and fields != (cur.get("fields") or {}):
        verified = _verify_fields(ctx, desc, settings, fields)
        if not verified.get("ok"):
            raise PlatformError(verified.get("message") or "账户自检未通过，未保存")
    want_default = bool(payload.get("default")) if "default" in payload else bool(cur.get("default"))
    if want_default:
        for a in accounts:
            a["default"] = False
    accounts[idx] = {**cur, "name": name, "fields": fields, "default": want_default}
    if not any(a.get("default") for a in accounts):
        accounts[0]["default"] = True
    _save_store(ctx, store)
    if pid == "facebook":
        _sync_facebook_config(ctx, accounts)
    ctx.audit("platform_account_update", "platform", pid,
              {"account_id": aid, "name": name, "primary": primary, "default": accounts[idx]["default"]})
    state = get_platform(ctx, pid)
    pub = next((a for a in state["accounts"] if a["id"] == aid), accounts[idx])
    return {"account": pub, "platform": state}


def delete_account(ctx: PlatformContext, pid: str, aid: str) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    settings = ctx.get_settings()
    store = _load_store(ctx)
    entry = _materialize_accounts(ctx, desc, store, settings)
    accounts = entry["accounts"]
    idx = next((i for i, a in enumerate(accounts) if a["id"] == aid), -1)
    if idx < 0:
        raise PlatformError("账户不存在")
    removed = accounts.pop(idx)
    if accounts and not any(a.get("default") for a in accounts):
        accounts[0]["default"] = True
    _save_store(ctx, store)
    if pid == "facebook":
        _sync_facebook_config(ctx, accounts)
    ctx.audit("platform_account_delete", "platform", pid,
              {"account_id": aid, "name": removed.get("name"), "primary": removed.get("primary")})
    return {"deleted": True, "account_id": aid, "platform": get_platform(ctx, pid)}


def default_account(ctx: PlatformContext, pid: str, aid: str) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    settings = ctx.get_settings()
    store = _load_store(ctx)
    entry = _materialize_accounts(ctx, desc, store, settings)
    accounts = entry["accounts"]
    idx = next((i for i, a in enumerate(accounts) if a["id"] == aid), -1)
    if idx < 0:
        raise PlatformError("账户不存在")
    for i, a in enumerate(accounts):
        a["default"] = (i == idx)
    _save_store(ctx, store)
    if pid == "facebook":
        _sync_facebook_config(ctx, accounts)
    ctx.audit("platform_account_default", "platform", pid, {"account_id": aid, "primary": accounts[idx].get("primary")})
    state = get_platform(ctx, pid)
    pub = next((a for a in state["accounts"] if a["id"] == aid), accounts[idx])
    return {"account": pub, "platform": state}


# ---------------------------------------------------------------------------
# Test / validate
# ---------------------------------------------------------------------------

def test_platform(ctx: PlatformContext, pid: str, *, live: bool = False) -> dict[str, Any]:
    desc = _BY_ID.get(pid)
    if not desc:
        raise PlatformError(f"未知渠道：{pid}")
    settings = ctx.get_settings()
    vault_data = ctx.read_vault()
    store = _load_store(ctx)
    state = _platform_state(ctx, desc, store, vault_data, settings)

    checks: list[dict[str, Any]] = []
    all_ok = True
    for field in state["fields"]:
        label = field["label"]
        required = bool(field["required"])
        if field["secret"]:
            is_set = bool(field.get("set"))
            source = field.get("source") or ""
            if is_set:
                src_cn = {"vault": "本机保险库", "env": "环境变量"}.get(source, "本机保险库")
                checks.append({"key": field["key"], "label": label, "required": required,
                               "ok": True, "skipped": False, "detail": f"已保存（{src_cn}）"})
            elif required:
                all_ok = False
                checks.append({"key": field["key"], "label": label, "required": True,
                               "ok": False, "skipped": False, "detail": "尚未保存"})
            else:
                checks.append({"key": field["key"], "label": label, "required": False,
                               "ok": True, "skipped": True, "detail": "可选，未填写"})
        else:
            val = str(field.get("value") or "")
            if not val:
                if required:
                    all_ok = False
                    checks.append({"key": field["key"], "label": label, "required": True,
                                   "ok": False, "skipped": False, "detail": "未填写"})
                else:
                    checks.append({"key": field["key"], "label": label, "required": False,
                                   "ok": True, "skipped": True, "detail": "可选，未填写"})
            else:
                pattern = field.get("pattern") or ""
                if pattern and not re.fullmatch(pattern, val):
                    all_ok = False
                    checks.append({"key": field["key"], "label": label, "required": required,
                                   "ok": False, "skipped": False,
                                   "detail": f"格式不正确：{field.get('hint') or field.get('placeholder')}"})
                else:
                    shown = val if len(val) <= 28 else val[:12] + "…" + val[-8:]
                    checks.append({"key": field["key"], "label": label, "required": required,
                                   "ok": True, "skipped": False, "detail": f"已填写：{shown}"})

    accounts = state["accounts"]
    if accounts:
        names = "、".join((a["name"] + " " + a.get("primary", "")).strip() for a in accounts[:3])
        checks.append({"key": "accounts", "label": "投放账户", "required": True, "ok": True,
                       "skipped": False,
                       "detail": f"已添加 {len(accounts)} 个账户：{names}{' 等' if len(accounts) > 3 else ''}"})
    else:
        all_ok = False
        checks.append({"key": "accounts", "label": "投放账户", "required": True, "ok": False,
                       "skipped": False, "detail": "未添加任何投放账户"})

    adapter_ready = bool(state["adapter_ready"])
    live_called = False
    if live and adapter_ready:
        if not all_ok:
            message = "配置不完整，未发送探测请求。"
        elif pid == "facebook":
            live_called = True
            try:
                from .client import make_client  # local import keeps module import cheap

                client = make_client(settings, live=True)
                info = client.debug_token()
                data = (info or {}).get("data") or {}
                valid = bool(data.get("is_valid", True))
                scopes = data.get("scopes") or []
                detail = "令牌有效" + (f" · 权限 {', '.join(scopes[:6])}" if scopes else "")
                checks.append({"key": "graph_api", "label": "Meta Graph API 探测", "required": True,
                               "ok": valid, "skipped": False, "detail": detail})
                if not valid:
                    all_ok = False
                message = ("真实探测完成：令牌有效，可进行 live 执行。" if valid
                           else "真实探测完成：令牌无效或已过期，请重新生成。")
            except Exception as exc:  # network / auth / permission errors
                all_ok = False
                msg = str(exc) or exc.__class__.__name__
                checks.append({"key": "graph_api", "label": "Meta Graph API 探测", "required": True,
                               "ok": False, "skipped": False, "detail": msg[:240]})
                message = "真实探测失败：" + msg[:160]
        else:
            acct = state.get("default_account") or {}
            fields = acct.get("fields") or {}
            probe = _verify_adapter_fields(ctx, desc, fields)
            live_called = bool(probe.get("live_called"))
            for chk in probe.get("checks") or []:
                checks.append({"key": chk.get("key", "api"), "label": chk.get("label", "平台 API 探测"),
                               "required": True, "ok": bool(chk.get("ok")),
                               "skipped": bool(chk.get("skipped")), "detail": chk.get("detail", "")})
            if not probe.get("ok"):
                all_ok = False
                message = probe.get("message") or "真实探测失败：平台 API 未通过核验。"
            elif live_called:
                message = f"真实探测完成：{probe.get('message') or '平台凭据有效'}。"
            else:
                message = probe.get("message") or "本地校验通过（该渠道联网核验接口待联调）。"
    else:
        if all_ok:
            if adapter_ready:
                message = "本地校验通过：渠道令牌与账户齐全，可干跑生成 API 载荷；勾选「真实探测」可进一步验证凭据。"
            else:
                message = "本地校验通过：字段完整、格式正确、账户已录入；该渠道 API 适配器待接入，未发送网络请求。"
        else:
            message = "本地校验未通过：请先补全标记为未配置的必填项（含至少一个投放账户）。"

    ctx.audit("platform_test", "platform", pid, {
        "ok": bool(all_ok), "live_requested": bool(live), "live_called": live_called,
        "missing": state["missing"], "accounts": state["accounts_count"],
    })
    return {
        "platform": pid,
        "name": state["name"],
        "ok": bool(all_ok),
        "live_called": live_called,
        "adapter_ready": adapter_ready,
        "accounts_count": state["accounts_count"],
        "checks": checks,
        "message": message,
        "status": state["status"],
        "status_label": state["status_label"],
        "missing": state["missing"],
    }
