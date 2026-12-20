"""测试→扩量工作流规划（纯计算 + 生成任务草稿，不联网）。

把 2026 专业投手的闭环落成两个规划器：
  - plan_test: 目标 CPA + 周预算 + 概念列表 → ABO 测试结构（每概念一个 ad set、
    等额预算、3×CPA 判读门槛、学习期可支撑 ad set 数）。
  - plan_scale: 赢家 ad set → CBO 扩量草稿（复用 post ID 保留社交证明、
    预算渐进 +20~30%、硬上限）。

输出是「草稿/提案」，默认不执行；真正建广告仍需走创建页或 API，且 dry-run 优先。
"""
from __future__ import annotations

from typing import Any

from . import targets as target_hub


def _num(value: Any, label: str, *, minimum: float = 0, maximum: float | None = None) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} 必须是数字") from exc
    if out < minimum or (maximum is not None and out > maximum):
        raise ValueError(f"{label} 超出允许范围")
    return out


def plan_test(payload: dict | None) -> dict:
    """生成 ABO 测试计划。concepts 为真正不同的创意概念（人/场景/角度/格式）。"""
    p = payload or {}
    account_id = str(p.get("account_id") or "").strip()
    weekly_budget = _num(p.get("weekly_budget"), "周预算", minimum=1)
    concepts = p.get("concepts") or []
    if not isinstance(concepts, list) or not concepts:
        raise ValueError("至少提供 1 个测试概念")
    concepts = [str(c).strip() for c in concepts if str(c).strip()]
    if not concepts:
        raise ValueError("概念名称不能为空")
    if len(concepts) != len(set(concepts)):
        raise ValueError("概念名称不能重复")

    goal_cfg = None
    if p.get("goal"):
        goal_cfg = p["goal"]
    derived = target_hub.derive(goal_cfg)
    if p.get("target_cpa") not in (None, ""):
        target_cpa = _num(p.get("target_cpa"), "目标 CPA", minimum=0.01)
    elif derived.get("available"):
        target_cpa = float(derived["target_cpa"])
    else:
        raise ValueError("请提供目标 CPA 或在投放目标中配置 AOV 与毛利率")

    guidance = target_hub.budget_guidance(weekly_budget=weekly_budget, target_cpa=target_cpa)
    max_sets = guidance["max_adsets"]
    test_share = _num(p.get("test_share", 0.25), "测试预算占比", minimum=0.05, maximum=0.5)
    test_budget = round(weekly_budget * test_share, 2)
    per_concept_week = round(test_budget / len(concepts), 2)
    per_concept_day = round(per_concept_week / 7, 2)
    read_threshold = round(3 * target_cpa, 2)

    units = []
    for name in concepts:
        units.append({
            "concept": name,
            "level": "adset",
            "budget_strategy": "adset",  # ABO：每概念等额预算，避免赢家吸走测试预算
            "daily_budget_minor": int(round(per_concept_day * 100)),
            "weekly_budget": per_concept_week,
            "read_threshold_spend": read_threshold,
            "read_rule": "花费达到 3×目标 CPA 后再判读；未达门槛不下结论",
            "status": "PAUSED",
        })

    warnings = []
    if len(concepts) > max_sets:
        warnings.append(
            f"概念数 {len(concepts)} 超过学习期可支撑的 {max_sets} 个 ad set；"
            f"按 50 转化/周口径，建议合并概念或提高周预算到约 "
            f"{round(len(concepts) * guidance['needed_per_adset_week'], 2)}")
    if test_budget < read_threshold * len(concepts):
        warnings.append(
            f"测试预算 {test_budget} 不足以让每个概念都花到 3×CPA（{read_threshold}）；"
            f"判读会不充分，建议提高测试占比或降低目标 CPA 口径")

    return {
        "type": "test", "account_id": account_id, "dry_run": True,
        "inputs": {"weekly_budget": weekly_budget, "target_cpa": target_cpa,
                   "test_share": test_share, "concepts": concepts},
        "derived": derived if derived.get("available") else {"available": False},
        "learning": guidance,
        "summary": {"concepts": len(concepts), "test_weekly_budget": test_budget,
                    "per_concept_daily": per_concept_day, "read_threshold_spend": read_threshold,
                    "max_supported_adsets": max_sets},
        "units": units, "warnings": warnings,
        "next": "在创建页按此结构建模；全部保持暂停，审阅后由人工决定是否开启",
    }


def plan_scale(payload: dict | None) -> dict:
    """生成 CBO 扩量草稿。winner 需含 adset_id / post_id（可选）。"""
    p = payload or {}
    account_id = str(p.get("account_id") or "").strip()
    winner = p.get("winner") or {}
    adset_id = str(winner.get("adset_id") or p.get("adset_id") or "").strip()
    if not adset_id:
        raise ValueError("请提供赢家 ad set 的 ID")
    current_daily = _num(p.get("current_daily_budget", winner.get("daily_budget", 0)),
                         "当前日预算", minimum=0.01)
    step = _num(p.get("step_percent", 20), "扩量步长百分比", minimum=1, maximum=50)
    hard_cap = _num(p.get("hard_cap_daily_budget", p.get("hard_cap", 0)),
                    "日预算硬上限", minimum=0)
    if hard_cap and hard_cap <= current_daily:
        raise ValueError("日预算硬上限必须大于当前日预算")
    new_daily = round(current_daily * (1 + step / 100), 2)
    if hard_cap:
        new_daily = min(new_daily, hard_cap)
    post_id = str(winner.get("post_id") or p.get("post_id") or "").strip()

    derived = target_hub.derive(p.get("goal"))
    steps = [
        {"seq": 1, "action": "create_campaign", "budget_strategy": "campaign",
         "campaign_budget_minor": int(round(new_daily * 100)),
         "bid_strategy": p.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP",
         "status": "PAUSED", "note": "新建 CBO 战役，全部保持暂停"},
        {"seq": 2, "action": "copy_winner_adset", "source_adset_id": adset_id,
         "note": "复制赢家 ad set 的受众/版位/优化事件；保留原结构，不做微调"},
        {"seq": 3, "action": "reuse_post", "post_id": post_id or None,
         "note": "用原 post ID 建广告以继承点赞评论；无 post ID 时需人工补齐" if post_id
                 else "缺少 post ID：无法继承社交证明，请手工指定后重试"},
        {"seq": 4, "action": "apply_cap", "hard_cap_daily_minor": int(round(hard_cap * 100)) if hard_cap else None,
         "note": "账户级硬上限兜底，规则不是实时安全网"},
    ]
    return {
        "type": "scale", "account_id": account_id, "dry_run": True,
        "inputs": {"winner_adset_id": adset_id, "post_id": post_id,
                   "current_daily_budget": current_daily, "step_percent": step,
                   "hard_cap_daily_budget": hard_cap or None},
        "derived": derived if derived.get("available") else {"available": False},
        "summary": {"new_daily_budget": new_daily,
                    "increase": round(new_daily - current_daily, 2),
                    "step_percent": step, "hard_cap": hard_cap or None},
        "steps": steps,
        "warnings": ([] if post_id else ["未提供 post ID，扩量广告无法继承社交证明"]),
        "next": "审阅草稿后在创建页执行；扩量步长保持 20~30%，每次只动一个变量",
    }


def templates() -> list[dict]:
    return [
        {"name": "ABO 概念测试", "type": "test",
         "desc": "每概念一个 ad set、等额预算；3×CPA 判读；先算学习期可承载数"},
        {"name": "CBO 赢家扩量", "type": "scale",
         "desc": "复制赢家结构 + 复用 post ID + 预算渐进 + 硬上限"},
    ]
