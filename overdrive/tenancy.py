"""Platform-side tenancy: customers, channel/strategy entitlements and plans.

Vocabulary
----------
* **Tenant / 客户** – a paying customer workspace.  Its users (``scope =
  'customer'``) only see that customer's data and only the channels / advanced
  strategies the platform operator has switched on for them.
* **Platform team / 平台团队** – the vendor's own accounts (``scope =
  'platform'``): ``super_admin`` (the developer/owner, sees everything incl.
  customer passwords) and ``platform_op`` (colleagues who may create customers,
  grant entitlements and reset passwords, but never reveal plaintext).
* **Entitlements** – ``features`` JSON on the tenant:
  ``{"channels": [...], "strategies": [...], "limits": {"max_users": 0,
  "max_accounts": 0}}``.  Empty channels/strategies means "nothing enabled" –
  the operator must switch capabilities on explicitly.
"""
from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from . import platforms as platform_hub
from .appstore import LocalStore, now_str

# ---------------------------------------------------------------------------
# Catalog (kept in sync with the real product surface)
# ---------------------------------------------------------------------------

CHANNELS: list[dict[str, Any]] = [
    {"id": p["id"], "label": p["short"], "name": p["name"], "color": p.get("color") or "#0a84ff"}
    for p in platform_hub.registry()
]
CHANNEL_IDS: tuple[str, ...] = tuple(c["id"] for c in CHANNELS)
CHANNEL_LABELS: dict[str, str] = {c["id"]: c["label"] for c in CHANNELS}

STRATEGIES: list[dict[str, str]] = [
    {"key": "cbo_abo", "label": "CBO / ABO 预算策略", "desc": "系列预算（CBO）与广告组预算（ABO）切换、CBO 规则拦截"},
    {"key": "resource_pools", "label": "资源池与策略组", "desc": "文案/受众/地域/落地页/监测/深链资源复用与策略组模板"},
    {"key": "cross_scale", "label": "叉乘批量扩量", "desc": "多账户 × 创意 × 地域/受众组合的叉乘预览与动态命名"},
    {"key": "auto_rules", "label": "自动规则巡检与回滚", "desc": "多条件巡检、执行门槛、dry-run 提议与回滚"},
    {"key": "guardrails", "label": "风控护栏 / Kill Switch", "desc": "账户级止损线、数量护栏与熔断"},
    {"key": "fatigue_signals", "label": "素材疲劳与信号诊断", "desc": "素材疲劳、相似度诊断、学习期检查与 CAPI / EMQ 只读审计"},
    {"key": "growth_plan", "label": "增长规划", "desc": "ABO 概念测试 → CBO 赢家扩量的规划工作流"},
    {"key": "live_exec", "label": "真实投放执行", "desc": "允许开启 live 向广告平台发送真实请求（仍需凭据与人工确认）"},
    {"key": "report_export", "label": "报表导出", "desc": "CSV 导出与外部报表分发"},
]
STRATEGY_KEYS: tuple[str, ...] = tuple(s["key"] for s in STRATEGIES)
STRATEGY_LABELS: dict[str, str] = {s["key"]: s["label"] for s in STRATEGIES}

PLANS: list[dict[str, Any]] = [
    {"id": "meta", "label": "基础版 · 仅 Meta", "desc": "只开通 Meta 渠道，适合起步团队",
     "channels": ["facebook"], "strategies": ["report_export"]},
    {"id": "growth", "label": "进阶版 · Meta + TikTok", "desc": "Meta + TikTok，附带资源池复用",
     "channels": ["facebook", "tiktok"], "strategies": ["resource_pools", "report_export"]},
    {"id": "pro", "label": "专业版 · Meta + TikTok + Google", "desc": "三大渠道 + 预算策略 / 规则巡检 / 疲劳诊断",
     "channels": ["facebook", "tiktok", "google"],
     "strategies": ["cbo_abo", "resource_pools", "auto_rules", "fatigue_signals", "report_export"]},
    {"id": "ultimate", "label": "旗舰版 · 全渠道 + 全策略", "desc": "全部渠道与全部高级投放策略（含真实执行）",
     "channels": list(CHANNEL_IDS), "strategies": list(STRATEGY_KEYS)},
]
PLAN_LABELS: dict[str, str] = {p["id"]: p["label"] for p in PLANS}

TENANT_STATUS = {"active": "正常", "suspended": "已停用", "expired": "已到期"}

# 新客户默认配置（平台超管在「系统设置」中维护；新建客户弹层自动带入，保存前仍可修改）
DEFAULT_PLATFORM_SETTINGS: dict[str, Any] = {
    "plan": "meta",
    "channels": ["facebook"],
    "strategies": ["report_export"],
    "limits": {"max_users": 0, "max_accounts": 0},
    "expires_days": 0,
}


def normalize_platform_settings(raw: Any) -> dict[str, Any]:
    """Validate the super-admin defaults for newly created customers."""
    raw = raw if isinstance(raw, dict) else {}
    base = DEFAULT_PLATFORM_SETTINGS
    plan = str(raw.get("plan") or base["plan"]).strip()
    if plan not in PLAN_LABELS and plan != "custom":
        plan = base["plan"]
    ch_raw = raw.get("channels") if "channels" in raw else base["channels"]
    st_raw = raw.get("strategies") if "strategies" in raw else base["strategies"]
    limits_in = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    limits: dict[str, int] = {}
    for key in ("max_users", "max_accounts"):
        try:
            val = int(limits_in.get(key) or 0)
        except (TypeError, ValueError):
            val = 0
        limits[key] = max(0, min(100000, val))
    try:
        days = int(raw.get("expires_days") or 0)
    except (TypeError, ValueError):
        days = 0
    days = max(0, min(3650, days))
    return {
        "plan": plan,
        "channels": _uniq_valid(ch_raw, CHANNEL_IDS),
        "strategies": _uniq_valid(st_raw, STRATEGY_KEYS),
        "limits": limits,
        "expires_days": days,
    }


def get_platform_settings(store: LocalStore) -> dict[str, Any]:
    try:
        saved = store.get_platform_settings()
    except Exception:  # noqa: BLE001 – table may be absent on pre-migration copies
        saved = {}
    return normalize_platform_settings(saved if saved else DEFAULT_PLATFORM_SETTINGS)


def save_platform_settings(store: LocalStore, raw: Any) -> dict[str, Any]:
    cfg = normalize_platform_settings(raw)
    store.save_platform_settings(cfg)
    store.audit("platform_settings_save", "platform", "settings", cfg)
    return cfg


def reset_platform_settings(store: LocalStore) -> dict[str, Any]:
    cfg = normalize_platform_settings(DEFAULT_PLATFORM_SETTINGS)
    store.save_platform_settings(cfg)
    store.audit("platform_settings_reset", "platform", "settings", cfg)
    return cfg


# ---------------------------------------------------------------------------
# Feature normalisation
# ---------------------------------------------------------------------------

def _uniq_valid(raw: Any, allowed: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    if isinstance(raw, (list, tuple, set)):
        for item in raw:
            key = str(item or "").strip()
            if key in allowed and key not in out:
                out.append(key)
    return out


def normalize_features(raw: Any) -> dict[str, Any]:
    """Keep only known channels / strategies and non-negative integer limits."""
    raw = raw if isinstance(raw, dict) else {}
    limits_in = raw.get("limits") if isinstance(raw.get("limits"), dict) else {}
    limits: dict[str, int] = {}
    for key in ("max_users", "max_accounts"):
        try:
            val = int(limits_in.get(key) or 0)
        except (TypeError, ValueError):
            val = 0
        limits[key] = max(0, val)
    return {
        "channels": _uniq_valid(raw.get("channels"), CHANNEL_IDS),
        "strategies": _uniq_valid(raw.get("strategies"), STRATEGY_KEYS),
        "limits": limits,
    }


def features_summary(features: Any) -> dict[str, Any]:
    feat = normalize_features(features)
    return {
        **feat,
        "channel_labels": [CHANNEL_LABELS[c] for c in feat["channels"]],
        "strategy_labels": [STRATEGY_LABELS[s] for s in feat["strategies"]],
    }


def _decode_tenant(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    try:
        out["features"] = normalize_features(json.loads(out.get("features") or "{}"))
    except (TypeError, json.JSONDecodeError):
        out["features"] = normalize_features({})
    out["status_label"] = TENANT_STATUS.get(str(out.get("status") or ""), str(out.get("status") or ""))
    out["expired"] = bool(out.get("expires_at") and str(out["expires_at"])[:10] < date.today().isoformat())
    return out


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------

def _slug_code(store: LocalStore, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")[:18] or "t"
    if re.search(r"[\u4e00-\u9fff]", str(name or "")):
        base = "t"
    code = base
    n = 1
    while store._q("SELECT id FROM tenants WHERE code = ?", (code,)):
        n += 1
        code = f"{base}{n}"
    return code


def list_tenants(store: LocalStore) -> list[dict[str, Any]]:
    rows = store._q("SELECT * FROM tenants ORDER BY id")
    return [_decode_tenant(r) for r in rows]


def get_tenant(store: LocalStore, tenant_id: int | None) -> dict[str, Any] | None:
    try:
        tid = int(tenant_id or 0)
    except (TypeError, ValueError):
        return None
    if tid <= 0:
        return None
    rows = store._q("SELECT * FROM tenants WHERE id = ?", (tid,))
    return _decode_tenant(rows[0]) if rows else None


def create_tenant(store: LocalStore, *, name: str, code: str = "", contact: str = "",
                  note: str = "", plan: str = "custom", features: Any = None,
                  expires_at: str = "") -> dict[str, Any]:
    name = str(name or "").strip()
    if not name:
        raise ValueError("客户名称不能为空")
    if len(name) > 80:
        raise ValueError("客户名称过长（最多 80 字符）")
    code = str(code or "").strip().lower()
    if code:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,30}", code):
            raise ValueError("客户编码只能用小写字母/数字/短横线（2-31 位）")
        if store._q("SELECT id FROM tenants WHERE code = ?", (code,)):
            raise ValueError(f"客户编码已存在：{code}")
    else:
        code = _slug_code(store, name)
    plan = str(plan or "custom")
    feat = normalize_features(features)
    ts = now_str()
    tid = store._exec(
        "INSERT INTO tenants (name, code, contact, note, status, plan, features, expires_at, "
        "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (name, code, str(contact or "")[:120], str(note or "")[:400], "active", plan,
         json.dumps(feat, ensure_ascii=False), str(expires_at or "")[:10], ts, ts),
    )
    store.audit("tenant_create", "tenant", tid, {"name": name, "code": code, "plan": plan,
                                                 "features": feat})
    return get_tenant(store, tid) or {}


def update_tenant(store: LocalStore, tenant_id: int, *, name: str | None = None,
                  contact: str | None = None, note: str | None = None,
                  status: str | None = None, plan: str | None = None,
                  features: Any = None, expires_at: str | None = None) -> dict[str, Any]:
    current = get_tenant(store, tenant_id)
    if not current:
        raise ValueError("客户不存在")
    fields: list[str] = []
    params: list[Any] = []
    if name is not None:
        name = str(name).strip()
        if not name:
            raise ValueError("客户名称不能为空")
        fields.append("name = ?"); params.append(name[:80])
    if contact is not None:
        fields.append("contact = ?"); params.append(str(contact)[:120])
    if note is not None:
        fields.append("note = ?"); params.append(str(note)[:400])
    if plan is not None:
        fields.append("plan = ?"); params.append(str(plan)[:40])
    if status is not None:
        if status not in ("active", "suspended"):
            raise ValueError("客户状态只能是 active / suspended")
        fields.append("status = ?"); params.append(status)
    if features is not None:
        feat = normalize_features(features)
        fields.append("features = ?"); params.append(json.dumps(feat, ensure_ascii=False))
    if expires_at is not None:
        fields.append("expires_at = ?"); params.append(str(expires_at or "")[:10])
    if fields:
        fields.append("updated_at = ?"); params.append(now_str())
        params.append(int(tenant_id))
        store._exec(f"UPDATE tenants SET {', '.join(fields)} WHERE id = ?", tuple(params))
        store.audit("tenant_update", "tenant", tenant_id, {"fields": len(fields) - 1})
    return get_tenant(store, tenant_id) or {}


def delete_tenant(store: LocalStore, tenant_id: int) -> None:
    current = get_tenant(store, tenant_id)
    if not current:
        raise ValueError("客户不存在")
    users = store._q("SELECT COUNT(*) AS n FROM users WHERE tenant_id = ?", (int(tenant_id),))
    count = int(users[0]["n"]) if users else 0
    if count > 0:
        raise ValueError(f"该客户下仍有 {count} 个用户；请先停用或删除这些用户后再删除客户")
    store._exec("DELETE FROM tenants WHERE id = ?", (int(tenant_id),))
    store.audit("tenant_delete", "tenant", tenant_id, {"name": current.get("name")})


def tenant_usable(tenant: dict[str, Any] | None) -> bool:
    if not tenant:
        return False
    if tenant.get("status") != "active":
        return False
    if tenant.get("expired"):
        return False
    return True


def allowed_features(tenant: dict[str, Any] | None) -> dict[str, set[str]]:
    """Feature sets that are actually usable right now (suspended/expired = none)."""
    if not tenant_usable(tenant):
        return {"channels": set(), "strategies": set()}
    feat = normalize_features(tenant.get("features"))
    return {"channels": set(feat["channels"]), "strategies": set(feat["strategies"])}
