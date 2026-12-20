"""Creative fatigue diagnostics over locally synced insights (stdlib only).

Official Meta basis: Creative limited when cost per result is above past ads
but under 2x; Creative fatigue when cost per result is >= 2x. Meta publishes
NO frequency threshold. Industry frequency/CTR rules are reported separately
and explicitly labelled as heuristics, never mixed into the official status.

Missing inputs are reported as ``unavailable``; they are never treated as 0.
This module only reads local insights and never changes an ad.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from .appstore import LocalStore

WINDOW_DAYS = 7
MIN_SPEND = 0.0

OFFICIAL_NOTE = (
    "Meta 官方口径：单次成效成本高于历史广告但不足 2 倍为 Creative limited，"
    "≥2 倍为 Creative fatigue；官方未公布 frequency 阈值。"
    "本工具以该对象前 7 日成本近似历史基线，并非 Ads Manager 的判定结果。"
)
HEURISTIC_NOTE = (
    "行业经验信号（非 Meta 官方）：7 日 frequency >3、CTR 较 14 日峰值跌 ≥20%、"
    "CPA 较基线升 ≥30%。仅用于预警，不作为自动动作依据。"
)
FREQUENCY_NOTE = (
    "frequency 为按日汇总估算（Σ曝光 ÷ Σ触达），与 Ads Manager 的 7 日去重口径可能不同。"
)


def _ratio(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den == 0:
        return None
    return round(num / den, 4)


def _pct(now: float | None, base: float | None) -> float | None:
    if now is None or base is None or base == 0:
        return None
    return round((now - base) / base * 100, 2)


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    spend = sum(float(r.get("spend") or 0) for r in rows)
    impressions = sum(int(r.get("impressions") or 0) for r in rows)
    clicks = sum(int(r.get("clicks") or 0) for r in rows)
    conversions = sum(float(r.get("conversions") or 0) for r in rows)
    reach = sum(int(r.get("reach") or 0) for r in rows)
    cpa = _ratio(spend, conversions) if conversions > 0 else None
    return {
        "spend": round(spend, 2),
        "impressions": impressions,
        "clicks": clicks,
        "conversions": round(conversions, 2),
        "reach": reach,
        "cpa": cpa,
        "ctr_pct": _ratio(clicks * 100, impressions),
        "cpm": _ratio(spend * 1000, impressions),
        "frequency": _ratio(impressions, reach) if reach > 0 else None,
        "conversion_rate_pct": _ratio(conversions * 100, clicks),
    }


def _recommendations(diagnosis: str) -> list[str]:
    if diagnosis in ("creative_fatigue", "creative_fatigue_suspected", "creative_limited"):
        return [
            "保持原广告在线——Meta 建议不要一看到疲劳就暂停，可能损失成效",
            "新建实质不同的创意：look / feel / storyline / message 至少改变 2 项；"
            "换标题、换配色、换裁剪不算新概念",
            "考虑扩大受众，触达尚未反复看到该素材的人",
            "不要给已疲劳素材直接加预算；先准备新概念再谈扩量",
        ]
    if diagnosis == "auction_pressure":
        return [
            "frequency 未升而 CPM 上升，优先排查竞价竞争与季节性；换素材无法解决需求侧涨价",
            "暂缓加预算，检查投放时段、版位与竞争环境",
        ]
    if diagnosis == "tracking_or_attribution":
        return [
            "CTR / CPM 未变但转化率骤降，先审计 Pixel / CAPI 与归因窗口",
            "核对 2026 归因口径变更（7/28 天浏览窗口移除、新增 engage-through）后再动预算",
        ]
    if diagnosis == "landing_page_or_offer":
        return [
            "CTR 稳定但 CPA 上升，问题更可能在落地页、报价或承接链路",
            "先检查页面转化漏斗，不要误判为素材疲劳",
        ]
    if diagnosis == "weak_creative":
        return [
            "该素材从一开始 CTR 就低，属于弱概念而非疲劳",
            "按不同人群动机 / 形式 / 证明方式重做概念，不做微调变体",
        ]
    return ["数据不足或指标缺失，继续积累 7 日窗口后再判定；缺失项显示 unavailable，不当作 0"]


def _diagnose(item: dict[str, Any]) -> str:
    official = item["official_status"]
    freq_now = item["current"]["frequency"]
    freq_base = item["baseline"]["frequency"]
    cpm_now = item["current"]["cpm"]
    cpm_base = item["baseline"]["cpm"]
    ctr_now = item["current"]["ctr_pct"]
    ctr_base = item["baseline"]["ctr_pct"]
    cvr_now = item["current"]["conversion_rate_pct"]
    cvr_base = item["baseline"]["conversion_rate_pct"]

    freq_up = (freq_now is not None and freq_base is not None
               and freq_now > freq_base * 1.1)
    cpm_up = (item["cpm_change_pct"] or 0) >= 25
    cpm_flat = (item["cpm_change_pct"] is not None
                and abs(item["cpm_change_pct"]) < 10)
    ctr_down = (item["ctr_drop_pct"] or 0) >= 10
    ctr_change = _pct(ctr_now, ctr_base)
    ctr_flat = ctr_change is not None and abs(ctr_change) < 10
    cvr_drop = (item["cvr_change_pct"] is not None
                and item["cvr_change_pct"] <= -50)
    cpa_up = (item["cpa_change_pct"] or 0) >= 30

    if freq_up and cpm_flat and ctr_down and (cpa_up or official in ("fatigue", "limited")):
        return "creative_fatigue"
    if cpm_up and not freq_up:
        return "auction_pressure"
    if cvr_drop and ctr_flat and cpm_flat:
        return "tracking_or_attribution"
    if ctr_flat and cpa_up:
        return "landing_page_or_offer"
    if official in ("fatigue", "limited"):
        return "creative_fatigue"
    if item["heuristic_trigger_count"] >= 2:
        return "creative_fatigue_suspected"
    if ctr_now is not None and ctr_now < 0.8:
        return "weak_creative"
    return "insufficient_data"


def analyze(store: LocalStore, *, account_id: str = "", days: int = 14,
            level: str | None = None, platform: str | None = None,
            account_ids: set[str] | list[str] | tuple[str, ...] | None = None) -> dict[str, Any]:
    """Build a read-only fatigue board from local insights rows."""
    days = max(7, min(90, int(days or 14)))
    rows = store.insights(account_id=account_id or None, level=level,
                          platform=platform or None)
    if account_ids is not None:
        allowed_acc = {str(a) for a in account_ids}
        rows = [r for r in rows if str(r.get("account_id") or "") in allowed_acc]
    if not rows:
        return {
            "source": "local_insights", "items": [],
            "summary": {"total": 0, "fatigue": 0, "limited": 0, "healthy": 0, "unavailable": 0},
            "data_quality": {"note": "本地库暂无 insights；先同步真实数据或说明数据不可用"},
            "official_basis": OFFICIAL_NOTE, "heuristic_basis": HEURISTIC_NOTE,
            "frequency_note": FREQUENCY_NOTE, "auto_action": "none",
        }

    all_dates = sorted({str(r.get("date") or "") for r in rows if r.get("date")})
    if not all_dates:
        return {"source": "local_insights", "items": [],
                "summary": {"total": 0, "fatigue": 0, "limited": 0, "healthy": 0, "unavailable": 0},
                "data_quality": {"note": "insights 行缺少 date，无法分窗"},
                "official_basis": OFFICIAL_NOTE, "heuristic_basis": HEURISTIC_NOTE,
                "frequency_note": FREQUENCY_NOTE, "auto_action": "none"}

    end = date.fromisoformat(all_dates[-1])
    recent_start = end - timedelta(days=WINDOW_DAYS - 1)
    prev_start = recent_start - timedelta(days=WINDOW_DAYS)
    peak_start = end - timedelta(days=days - 1)

    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row.get("account_id") or ""), str(row.get("entity_id") or ""),
               str(row.get("level") or "campaign"))
        groups.setdefault(key, []).append(row)

    items: list[dict[str, Any]] = []
    for (aid, eid, lvl), group in groups.items():
        recent, baseline, peak_rows = [], [], []
        for row in group:
            try:
                day = date.fromisoformat(str(row.get("date") or ""))
            except ValueError:
                continue
            if recent_start <= day <= end:
                recent.append(row)
            if prev_start <= day < recent_start:
                baseline.append(row)
            if peak_start <= day <= end:
                peak_rows.append(row)

        if not recent:
            continue
        cur = _aggregate(recent)
        if cur["spend"] < MIN_SPEND:
            continue
        base = _aggregate(baseline) if baseline else _aggregate([])
        base_available = bool(baseline)

        cpa_ratio = _ratio(cur["cpa"], base["cpa"]) if base_available else None
        if cpa_ratio is None:
            official = "unavailable"
        elif cpa_ratio >= 2:
            official = "fatigue"
        elif cpa_ratio > 1:
            official = "limited"
        else:
            official = "healthy"

        ctr_by_day = []
        for row in peak_rows:
            one = _aggregate([row])
            if one["ctr_pct"] is not None:
                ctr_by_day.append(one["ctr_pct"])
        peak_ctr = max(ctr_by_day) if ctr_by_day else None
        ctr_drop = None
        if peak_ctr and cur["ctr_pct"] is not None:
            ctr_drop = round(max(0.0, (peak_ctr - cur["ctr_pct"]) / peak_ctr * 100), 2)

        cpa_change = _pct(cur["cpa"], base["cpa"]) if base_available else None
        cpm_change = _pct(cur["cpm"], base["cpm"]) if base_available else None
        cvr_change = _pct(cur["conversion_rate_pct"], base["conversion_rate_pct"]) if base_available else None

        heuristics = {
            "frequency_gt_3": bool(cur["frequency"] is not None and cur["frequency"] > 3),
            "ctr_drop_ge_20": bool(ctr_drop is not None and ctr_drop >= 20),
            "cpa_up_ge_30": bool(cpa_change is not None and cpa_change >= 30),
        }
        trigger_count = sum(1 for v in heuristics.values() if v)

        item = {
            "account_id": aid, "entity_id": eid, "entity_name":
                str(recent[-1].get("entity_name") or eid), "level": lvl,
            "platform": str(recent[-1].get("platform") or "facebook"),
            "currency": str(recent[-1].get("currency") or "USD"),
            "window_end": end.isoformat(),
            "baseline_available": base_available,
            "current": cur,
            "baseline": base if base_available else {k: None for k in cur},
            "official_status": official,
            "cpa_ratio": round(cpa_ratio, 2) if cpa_ratio is not None else None,
            "cpa_change_pct": cpa_change,
            "cpm_change_pct": cpm_change,
            "cvr_change_pct": cvr_change,
            "ctr_peak_14d_pct": peak_ctr,
            "ctr_drop_pct": ctr_drop,
            "frequency_basis": FREQUENCY_NOTE,
            "heuristics": heuristics,
            "heuristic_trigger_count": trigger_count,
        }
        item["diagnosis"] = _diagnose(item)
        item["recommendations"] = _recommendations(item["diagnosis"])
        item["auto_action"] = "none"
        items.append(item)

    missing_base = sum(1 for i in items if not i["baseline_available"])
    missing_freq = sum(1 for i in items if i["current"]["frequency"] is None)
    hint = ""
    if items and missing_base == len(items):
        hint = ("本地 insights 缺少前 7 日基线（通常只同步了 7 天数据）。"
                "请用更长日期范围同步真实数据后再判定；演示数据默认只有 7 天。")
    elif items and missing_freq * 2 >= len(items):
        hint = ("多数对象缺少 reach / frequency 字段。该字段需从 Meta Insights 同步，"
                "且广告（ad）层级的数据更能反映素材疲劳。")

    status_order = {"fatigue": 0, "limited": 1, "unavailable": 2, "healthy": 3}
    items.sort(key=lambda i: (status_order.get(i["official_status"], 9),
                              -(i["cpa_ratio"] or 0), -(i["current"]["spend"])))

    return {
        "source": "local_insights",
        "window_days": WINDOW_DAYS,
        "baseline_days": WINDOW_DAYS,
        "window_end": end.isoformat(),
        "items": items,
        "summary": {
            "total": len(items),
            "fatigue": sum(1 for i in items if i["official_status"] == "fatigue"),
            "limited": sum(1 for i in items if i["official_status"] == "limited"),
            "healthy": sum(1 for i in items if i["official_status"] == "healthy"),
            "unavailable": sum(1 for i in items if i["official_status"] == "unavailable"),
            "heuristic_triggers": sum(1 for i in items if i["heuristic_trigger_count"] >= 2),
        },
        "data_quality": {
            "missing_frequency": missing_freq,
            "missing_baseline": missing_base,
            "hint": hint,
            "note": "缺失指标一律显示 unavailable；不按 0 参与判定",
        },
        "official_basis": OFFICIAL_NOTE,
        "heuristic_basis": HEURISTIC_NOTE,
        "frequency_note": FREQUENCY_NOTE,
        "auto_action": "none",
    }
