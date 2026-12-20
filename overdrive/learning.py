"""Learning-phase and significant-edit advisory for task drafts.

Meta resets the learning phase after significant edits. This module inspects a
task draft (and an optional previous version) and returns advisories only. It
never changes a task and never calls Meta.
"""
from __future__ import annotations

from typing import Any

LEARNING_NOTE = (
    "Meta 学习期通常需要约 7 天与约 50 个优化事件；期间频繁大幅改动会重置学习。"
    "本检查只给提醒，不修改任务，也不阻止创建。"
)

# Fields whose change is treated as a significant edit by practitioners.
SENSITIVE_FIELDS = {
    "targeting": "定向",
    "placements": "版位",
    "optimization_goal": "优化目标",
    "promotion_type": "推广目标",
    "bid_strategy": "竞价策略",
    "bid_amount": "出价",
    "creatives": "创意",
    "ad_creative_id": "创意",
    "creative": "创意",
    "facebook_page_id": "主页",
    "pixel_id": "Pixel",
    "conversion_event": "转化事件",
    "attribution_spec": "归因窗口",
}
BUDGET_FIELDS = ("daily_budget", "lifetime_budget")


def _norm(value: Any) -> str:
    if isinstance(value, (dict, list)):
        import json
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    return str(value)


def _pct(now: float, before: float) -> float | None:
    if not before:
        return None
    return round((now - before) / before * 100, 1)


def review(task: dict | None, *, baseline: dict | None = None) -> dict[str, Any]:
    """Advisory review of one task draft. ``baseline`` is the previous version."""
    task = task or {}
    advisories: list[dict[str, Any]] = []

    def add(level: str, title: str, detail: str) -> None:
        advisories.append({"level": level, "title": title, "detail": detail})

    is_new = not baseline
    if is_new:
        add("info", "新对象会进入学习期",
            "创建后 7 天内尽量不要改定向、创意、版位或竞价策略；如需调整，优先新建广告而不是改动在线广告。")

    for field in BUDGET_FIELDS:
        now = task.get(field)
        if now is None:
            continue
        before = (baseline or {}).get(field)
        if before is not None:
            change = _pct(float(now or 0), float(before or 0))
            if change is not None and abs(change) >= 20:
                add("warn", f"{field} 变化 {change}%",
                    "预算变化达到 20% 通常视为 significant edit，可能重置学习；建议逐步调整或新建广告组。")
        elif is_new:
            add("info", f"{field} 已设置",
                "新广告组设置预算后进入学习期，跑满约 50 个优化事件前尽量保持配置稳定。")

    if baseline:
        for field, label in SENSITIVE_FIELDS.items():
            if field in task and field in baseline and _norm(task[field]) != _norm(baseline[field]):
                add("warn", f"修改了{label}", f"字段 {field} 的变更通常会重置学习期，请确认确有必要。")
            elif field in task and field not in baseline:
                add("warn", f"新增了{label}", f"字段 {field} 在本次编辑中新增，等同显著改动。")

    creatives = task.get("creatives") or task.get("creative") or []
    if isinstance(creatives, list) and len(creatives) > 1:
        add("info", f"本次包含 {len(creatives)} 条创意",
            "相似素材会被 Meta 归为同一创意、共享学习并互相抢量；请先做多元化去重检查。")

    ads = task.get("ads")
    if isinstance(ads, list) and len(ads) > 1:
        add("warn", f"一次新增 {len(ads)} 条广告",
            "在同一广告组里新增多条广告会重新分配学习预算；建议先少量测试，再复制赢家。")

    if str(task.get("status") or "").upper() == "ACTIVE":
        add("info", "创建后即为 ACTIVE",
            "默认建议先 PAUSED 草稿，人工审阅后再启用；本工具不会自动启用任何对象。")

    if not advisories:
        add("info", "未发现显著改动", "当前任务没有触发学习期提醒的字段。")

    return {
        "advisories": advisories,
        "significant_edit": any(a["level"] == "warn" for a in advisories),
        "learning_reset_risk": any(a["level"] == "warn" for a in advisories),
        "baseline_available": bool(baseline),
        "task_name": str(task.get("name") or task.get("campaign_name") or ""),
        "note": LEARNING_NOTE,
        "auto_action": "none",
    }
