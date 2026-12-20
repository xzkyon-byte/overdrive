"""Account-level kill switch and budget guardrails (read-only proposals).

This module NEVER calls Meta. It evaluates locally synced insights and returns
pause/budget proposals that require explicit human approval elsewhere. Missing
data is reported as unavailable rather than being treated as zero.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .appstore import LocalStore

DEFAULT_CONFIG = {
    "account_id": "",
    "enabled": True,
    "daily_cap": 0,          # account daily spend cap, in account currency
    "adset_cap": 0,          # per-adset daily spend cap
    "kill_switch": True,     # propose pausing every active entity on breach
    "level": "campaign",     # pause scope fallback when only account rows exist
    "note": "",
}

BASIS_NOTE = (
    "本地护栏只读取已同步的 insights，且只生成暂停/降预算提议；"
    "不会自动调用 Meta。真实执行需在人工审批后另行操作。"
)


def validate_config(raw: dict | None) -> dict:
    cfg = {**DEFAULT_CONFIG, **(raw or {})}
    cfg["account_id"] = str(cfg.get("account_id") or "").strip()
    for key in ("daily_cap", "adset_cap"):
        try:
            value = float(cfg.get(key) or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} 必须是数字") from exc
        if value < 0:
            raise ValueError(f"{key} 不能为负数")
        cfg[key] = value
    cfg["level"] = str(cfg.get("level") or "campaign")
    if cfg["level"] not in ("campaign", "adset", "ad"):
        raise ValueError("level 只能是 campaign / adset / ad")
    for key in ("enabled", "kill_switch"):
        cfg[key] = bool(cfg.get(key, True))
    cfg["note"] = str(cfg.get("note") or "")
    return cfg


def _day_rows(store: LocalStore, account_id: str, *, on: date | None = None) -> tuple[str, list[dict], str]:
    rows = store.insights(account_id=account_id or None)
    if not rows:
        return "", [], "本地库暂无 insights，无法评估账户日消耗"
    wanted = on.isoformat() if on else datetime.now().strftime("%Y-%m-%d")
    same_day = [r for r in rows if str(r.get("date") or "") == wanted]
    if same_day:
        return wanted, same_day, ""
    dates = sorted({str(r.get("date") or "") for r in rows if r.get("date")})
    if not dates:
        return "", [], "insights 缺少 date 字段，无法评估"
    latest = dates[-1]
    return latest, [r for r in rows if str(r.get("date") or "") == latest], (
        f"今天（{wanted}）尚无本地数据，已改用最近一天 {latest} 作为评估基准"
    )


def evaluate(store: LocalStore, cfg: dict, *, on: date | None = None,
             account_ids: set[str] | list[str] | tuple[str, ...] | None = None) -> dict[str, Any]:
    """Return a read-only guardrail assessment. No writes, no API calls."""
    cfg = validate_config(cfg)
    if not cfg["enabled"]:
        return {
            "status": "disabled", "enabled": False, "config": cfg,
            "basis_date": None, "spend": None, "currency": None,
            "breaches": [], "proposals": [], "notes": ["护栏已停用"],
            "basis": BASIS_NOTE, "auto_action": "none",
        }

    basis_date, rows, note = _day_rows(store, cfg["account_id"], on=on)
    if account_ids is not None:
        allowed_acc = {str(a) for a in account_ids}
        rows = [r for r in rows if str(r.get("account_id") or "") in allowed_acc]
    notes = [note] if note else []
    if not rows:
        return {
            "status": "unavailable", "enabled": True, "config": cfg,
            "basis_date": basis_date, "spend": None, "currency": None,
            "breaches": [], "proposals": [], "notes": notes,
            "basis": BASIS_NOTE, "auto_action": "none",
        }

    spend = round(sum(float(r.get("spend") or 0) for r in rows), 2)
    currency = str(rows[0].get("currency") or "USD")
    breaches: list[dict[str, Any]] = []
    proposals: list[dict[str, Any]] = []

    cap = cfg["daily_cap"]
    if cap > 0 and spend > cap:
        breaches.append({
            "scope": "account", "entity_id": cfg["account_id"] or "(all)",
            "spend": spend, "cap": cap, "currency": currency,
            "over_by": round(spend - cap, 2),
            "reason": f"账户日消耗 {spend} {currency} 已超过硬上限 {cap}",
        })
        if cfg["kill_switch"]:
            seen: set[tuple[str, str]] = set()
            for row in rows:
                key = (str(row.get("level") or cfg["level"]), str(row.get("entity_id") or ""))
                if not key[1] or key in seen:
                    continue
                seen.add(key)
                proposals.append({
                    "action": "pause", "level": key[0], "entity_id": key[1],
                    "entity_name": str(row.get("entity_name") or key[1]),
                    "reason": "账户级 kill switch 触发；需人工审批后执行",
                    "requires_approval": True,
                })

    adset_cap = cfg["adset_cap"]
    if adset_cap > 0:
        adset_rows = [r for r in rows if str(r.get("level") or "") == "adset"]
        if not adset_rows:
            notes.append("本地 insights 没有 adset 层级数据，单 ad set 上限无法评估（unavailable）")
        else:
            buckets: dict[str, dict[str, Any]] = {}
            for row in adset_rows:
                eid = str(row.get("entity_id") or "")
                b = buckets.setdefault(eid, {"spend": 0.0, "name": str(row.get("entity_name") or eid)})
                b["spend"] += float(row.get("spend") or 0)
            for eid, b in sorted(buckets.items()):
                if b["spend"] > adset_cap:
                    breaches.append({
                        "scope": "adset", "entity_id": eid, "spend": round(b["spend"], 2),
                        "cap": adset_cap, "currency": currency,
                        "over_by": round(b["spend"] - adset_cap, 2),
                        "reason": f"广告组 {b['name']} 日消耗 {round(b['spend'], 2)} 超过上限 {adset_cap}",
                    })
                    proposals.append({
                        "action": "pause", "level": "adset", "entity_id": eid,
                        "entity_name": b["name"],
                        "reason": "单广告组预算上限触发；需人工审批后执行",
                        "requires_approval": True,
                    })

    if cap <= 0 and adset_cap <= 0:
        notes.append("尚未设置任何上限；保存账户日上限或单广告组上限后才会判定")

    status = "breach" if breaches else ("unavailable" if not rows else "ok")
    return {
        "status": status, "enabled": True, "config": cfg,
        "basis_date": basis_date, "spend": spend, "currency": currency,
        "breaches": breaches, "proposals": proposals, "notes": notes,
        "basis": BASIS_NOTE, "auto_action": "none",
    }


# ---- count quota (数量维度，与金额上限叠加) ---------------------------------

QUOTA_NOTE = (
    "数量额度为提交前硬校验：先校验个人剩余，再校验企业剩余；"
    "命中多条时默认额度与白名单取最大值，白名单只能放宽不能收窄。"
    "额度数字来自本地配置；无配置或未同步时不伪造为 0，返回 unavailable。"
)


def _quota_config(store: LocalStore) -> dict[str, Any]:
    row = store.get_quota("default")
    return (row or {}).get("config") or {}


def check_quota(store: LocalStore, *, requested: int, actor: str = "",
                 period: str | None = None) -> dict[str, Any]:
    """Read-only pre-submit count-quota check. Returns a decision, never writes."""
    period = period or datetime.now().strftime("%Y-%m")
    cfg = _quota_config(store)
    if not cfg:
        return {"status": "unavailable", "allowed": None,
                "reason": "未配置数量额度，无法校验（不把 0 当作通过）",
                "requested": requested, "period": period, "basis": QUOTA_NOTE,
                "auto_action": "none"}
    try:
        requested_n = int(requested)
    except (TypeError, ValueError):
        return {"status": "unavailable", "allowed": None,
                "reason": "申请数量不是整数", "requested": requested,
                "period": period, "basis": QUOTA_NOTE, "auto_action": "none"}
    if requested_n < 0:
        return {"status": "blocked", "allowed": False, "reason": "申请数量不能为负",
                "requested": requested_n, "period": period, "basis": QUOTA_NOTE,
                "auto_action": "none"}

    month_cap = int(cfg.get("monthly_total") or 0)
    personal_cap = int(cfg.get("personal_default") or 0)
    whitelist = cfg.get("whitelist") or {}
    if not isinstance(whitelist, dict):
        whitelist = {}
    personal = int(whitelist.get(actor, personal_cap) or 0) if actor else personal_cap
    personal = max(personal_cap, personal)  # whitelist may only relax
    enterprise_used = 0
    for other in cfg.get("seed_used") or []:
        try:
            enterprise_used += int(other)
        except (TypeError, ValueError):
            continue
    enterprise_used += store.quota_usage("__all__", period)
    actor_used = store.quota_usage(actor or "__anon__", period)

    checks = []
    if personal > 0:
        remaining = personal - actor_used
        checks.append({"scope": "personal", "actor": actor or "(anon)", "cap": personal,
                       "used": actor_used, "remaining": remaining,
                       "ok": requested_n <= remaining})
    if month_cap > 0:
        remaining = month_cap - enterprise_used
        checks.append({"scope": "enterprise", "cap": month_cap,
                       "used": enterprise_used, "remaining": remaining,
                       "ok": requested_n <= remaining})
    if not checks:
        return {"status": "unavailable", "allowed": None,
                "reason": "数量额度配置为空（monthly_total / personal_default 均未设置）",
                "requested": requested_n, "period": period, "basis": QUOTA_NOTE,
                "auto_action": "none"}
    blocked = [c for c in checks if not c["ok"]]
    return {
        "status": "blocked" if blocked else "ok",
        "allowed": not blocked,
        "requested": requested_n, "period": period, "checks": checks,
        "reason": "数量额度不足" if blocked else "数量额度校验通过",
        "basis": QUOTA_NOTE, "auto_action": "none",
    }


def commit_quota(store: LocalStore, *, actor: str, requested: int,
                 period: str | None = None) -> dict[str, Any]:
    """Record usage only after an explicit, approved submit. Caller must gate live."""
    period = period or datetime.now().strftime("%Y-%m")
    decision = check_quota(store, requested=requested, actor=actor, period=period)
    if not decision.get("allowed"):
        return decision
    store.bump_quota_usage("__all__", period, int(requested))
    store.bump_quota_usage(actor or "__anon__", period, int(requested))
    store.audit("quota_commit", "quota", period, {"actor": actor, "created": int(requested)})
    return {**decision, "committed": True}
