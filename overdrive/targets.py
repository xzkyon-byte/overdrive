"""投放目标与盈亏线推导（纯计算，不联网、不写库）。

专业投手的所有止损/扩量阈值都应从同一条盈亏线推导，而不是手填。
本模块把「客单价 AOV + 毛利率 + 目标 ROAS」转成：
  - 盈亏平衡 ROAS = 1 / 毛利率
  - 盈亏平衡 CPA = AOV × 毛利率  (= AOV / 盈亏 ROAS)
  - 目标 CPA     = AOV / 目标 ROAS
并给出 Meta 学习期所需的最少 ad set / 预算等建议。

红线：输入缺失时输出 unavailable=None 并说明原因，绝不把缺失当成 0。
"""
from __future__ import annotations

from typing import Any

UNAVAILABLE = None  # 缺失指标统一用 None，前端显示 unavailable

DEFAULT_TARGET = {
    "aov": 0.0,            # 客单价（主要货币单位）
    "gross_margin": 0.0,   # 毛利率，0 < x <= 1
    "target_roas": 0.0,    # 目标 ROAS（可选，0 表示用盈亏线）
    "currency": "USD",
    "note": "",
}

LEARNING_EVENTS_PER_WEEK = 50  # Meta 官方口径：ad set 一周约 50 个优化事件出学习期


def validate_target(config: dict | None) -> dict:
    if not isinstance(config, dict):
        raise ValueError("投放目标配置必须是对象")
    merged = {**DEFAULT_TARGET, **(config or {})}
    for key in ("aov", "gross_margin", "target_roas"):
        try:
            merged[key] = float(merged[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} 必须是数字") from exc
    if merged["aov"] <= 0:
        raise ValueError("客单价 AOV 必须大于 0")
    if not 0 < merged["gross_margin"] <= 1:
        raise ValueError("毛利率必须在 (0, 1] 之间，例如 0.55 表示 55%")
    if merged["target_roas"] < 0:
        raise ValueError("目标 ROAS 不能为负")
    merged["currency"] = str(merged.get("currency") or "USD").upper()[:8]
    merged["note"] = str(merged.get("note") or "")[:500]
    return merged


def derive(config: dict | None) -> dict:
    """从目标配置推导盈亏线。任何缺项都返回 unavailable 而不是 0。"""
    try:
        cfg = validate_target(config)
    except ValueError as exc:
        return {"available": False, "reason": str(exc),
                "break_even_roas": UNAVAILABLE, "break_even_cpa": UNAVAILABLE,
                "target_cpa": UNAVAILABLE, "target_roas": UNAVAILABLE}

    aov, margin = cfg["aov"], cfg["gross_margin"]
    be_roas = round(1 / margin, 4)
    be_cpa = round(aov * margin, 2)
    if cfg["target_roas"] > 0:
        target_roas = round(cfg["target_roas"], 4)
        target_cpa = round(aov / target_roas, 2)
        feasible = target_roas >= be_roas
    else:
        target_roas = be_roas
        target_cpa = be_cpa
        feasible = True

    return {
        "available": True, "reason": "",
        "aov": aov, "gross_margin": margin, "currency": cfg["currency"],
        "break_even_roas": be_roas, "break_even_cpa": be_cpa,
        "target_roas": target_roas, "target_cpa": target_cpa,
        "target_feasible": feasible,
        "warning": "" if feasible else
                   "目标 ROAS 低于盈亏线，按此目标投放仍会亏损；建议至少设为盈亏平衡 ROAS",
        "note": cfg["note"],
    }


def resolve_threshold(config: dict | None, metrics: dict | None) -> dict:
    """把规则的阈值引用（如 @target_cpa）解析为实际数字。"""
    ref = str((config or {}).get("value_ref") or "").strip().lstrip("@")
    if not ref:
        return {"value": (config or {}).get("value"), "ref": "", "available": True}
    if not metrics:
        return {"value": None, "ref": ref, "available": False,
                "reason": "未配置投放目标"}
    derived = derive(metrics)
    key_map = {
        "target_cpa": "target_cpa", "盈亏cpa": "target_cpa",
        "breakeven_cpa": "break_even_cpa", "盈亏平衡cpa": "break_even_cpa",
        "target_roas": "target_roas", "目标roas": "target_roas",
        "breakeven_roas": "break_even_roas", "盈亏roas": "break_even_roas",
    }
    key = key_map.get(ref.lower())
    value = derived.get(key) if key else None
    return {"value": value, "ref": ref, "available": value is not None,
            "reason": derived.get("reason", "") if value is None else ""}


def budget_guidance(*, weekly_budget: float, target_cpa: float,
                    events: int = LEARNING_EVENTS_PER_WEEK) -> dict:
    """按学习期事件数估算可支撑的 ad set 数量与每 ad set 周预算。"""
    try:
        weekly_budget = float(weekly_budget)
        target_cpa = float(target_cpa)
        events = int(events)
    except (TypeError, ValueError) as exc:
        raise ValueError("预算与目标 CPA 必须是数字") from exc
    if weekly_budget <= 0 or target_cpa <= 0 or events <= 0:
        raise ValueError("预算、目标 CPA、事件数都必须大于 0")
    need = target_cpa * events
    max_sets = max(1, int(weekly_budget // need))
    return {
        "weekly_budget": round(weekly_budget, 2), "target_cpa": round(target_cpa, 2),
        "events_per_adset_week": events, "needed_per_adset_week": round(need, 2),
        "max_adsets": max_sets,
        "per_adset_weekly": round(weekly_budget / max_sets, 2),
        "per_adset_daily": round(weekly_budget / max_sets / 7, 2),
        "warning": "" if max_sets > 1 else
                   "周预算不足以让 2 个以上 ad set 各凑够 50 个转化；建议合并受众或提高预算",
    }


def templates(derived: dict | None = None) -> list[dict]:
    """给出可直接采用的规则模板；阈值优先用盈亏线引用。"""
    d = derived or {}
    use_ref = d.get("available")
    cpa_value = "@target_cpa" if use_ref else d.get("target_cpa")
    be_cpa = "@break_even_cpa" if use_ref else d.get("break_even_cpa")
    out = [
        {"name": "止损：高消耗零转化", "desc": "花费达 3×目标 CPA 且无转化 → 暂停（先仅通知）",
         "config": {"conditions": [
             {"metric": "spend", "operator": ">=", "value": 0, "value_ref": "@target_cpa"},
             {"metric": "conversions", "operator": "==", "value": 0}],
             "action": {"type": "notify"}, "dry_run": True, "window": "latest",
             "guards": {"min_age_min": 4320, "min_impressions": 1000}}},
        {"name": "疲劳预警：频次高且 CPA 恶化", "desc": "频次 > 3 且 CPA 超盈亏线 → 仅通知",
         "config": {"conditions": [
             {"metric": "frequency", "operator": ">", "value": 3},
             {"metric": "cpa", "operator": ">", "value_ref": "@break_even_cpa"}],
             "action": {"type": "notify"}, "dry_run": True, "window": "7d",
             "guards": {"min_impressions": 5000}}},
        {"name": "扩量：达标后渐进加预算", "desc": "ROAS 达标且转化 ≥10 → 预算 +15%（有上限）",
         "config": {"conditions": [
             {"metric": "roas", "operator": ">=", "value_ref": "@target_roas"},
             {"metric": "conversions", "operator": ">=", "value": 10}],
             "action": {"type": "scale_budget", "value": 15, "max_daily_budget": 0},
             "dry_run": True, "window": "7d",
             "guards": {"min_conversions": 10, "cooldown_min": 1440}}},
        {"name": "超支预警", "desc": "单日消耗超过账户日预算 → 仅通知",
         "config": {"conditions": [{"metric": "spend", "operator": ">", "value": 0}],
                    "action": {"type": "notify"}, "dry_run": True, "window": "today",
                    "guards": {"max_actions_per_day": 20}}},
    ]
    return out
