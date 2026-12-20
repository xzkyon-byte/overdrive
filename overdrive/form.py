"""Conversion from the creation form to a rich task document.

Pure functions, no network. The result feeds `queue.build_plan`, which also
keeps accepting the older flat task format for CLI/JSON users.
"""
from __future__ import annotations

from typing import Any

CREATIVE_TYPES = {"image", "video", "post"}
BID_STRATEGIES = {
    "LOWEST_COST_WITHOUT_CAP",
    "COST_CAP",
    "LOWEST_COST_WITH_MIN_ROAS",
    "LOWEST_COST_WITH_BID_CAP",
}
OPTIMIZATION_GOALS = {
    "OFFSITE_CONVERSIONS", "VALUE", "CONVERSATIONS", "LINK_CLICKS", "LANDING_PAGE_VIEWS",
    "LEAD_GENERATION", "QUALITY_LEAD", "QUALITY_CALL", "IMPRESSIONS", "REACH",
    "POST_ENGAGEMENT", "PAGE_LIKES", "THRUPLAY", "VIDEO_VIEWS", "APP_INSTALLS",
    "EVENT_RESPONSES", "REPLIES", "AD_RECALL_LIFT",
}
# Optimization goals that read conversion signals from a pixel.
PIXEL_REQUIRED_GOALS = {
    "OFFSITE_CONVERSIONS", "VALUE", "LANDING_PAGE_VIEWS", "LEAD_GENERATION", "QUALITY_LEAD",
}
BILLING_EVENTS = {"IMPRESSIONS", "LINK_CLICKS", "POST_ENGAGEMENT", "THRUPLAY", "PAGE_LIKES",
                  "APP_INSTALLS", "OFFER_CLAIMS"}
SPECIAL_AD_CATEGORIES = {
    "HOUSING", "EMPLOYMENT", "CREDIT", "ISSUES_ELECTIONS_POLITICS",
    "ONLINE_GAMBLING_AND_GAMING", "FINANCIAL_PRODUCTS_SERVICES",
}
ATTRIBUTION_PAIRS = {
    ("CLICK_THROUGH", 1), ("CLICK_THROUGH", 7),
    ("VIEW_THROUGH", 1),
    ("ENGAGED_VIDEO_VIEW", 1), ("ENGAGED_VIDEO_VIEW", 7),
}
BUDGET_TYPES = {"daily", "lifetime"}


def _as_int(value: Any, field: str, *, minimum: int | None = None, maximum: int | None = None) -> int:
    if value in (None, ""):
        raise ValueError(f"{field} 必填")
    try:
        number = int(float(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} 必须是数字") from exc
    if minimum is not None and number < minimum:
        raise ValueError(f"{field} 不能小于 {minimum}")
    if maximum is not None and number > maximum:
        raise ValueError(f"{field} 不能大于 {maximum}")
    return number


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _clean(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if value is None or value == "" or value == [] or value == {}:
            continue
        out[key] = value
    return out


def _normalize_creative(item: dict[str, Any], index: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError(f"第 {index} 个创意格式错误")
    kind = item.get("type") or "image"
    if kind not in CREATIVE_TYPES:
        raise ValueError(f"第 {index} 个创意类型不支持：{kind}")
    creative = _clean({
        "type": kind,
        "path": item.get("path"),
        "image_hash": item.get("image_hash"),
        "video_id": item.get("video_id"),
        "post_id": item.get("post_id"),
        "headline": item.get("headline"),
        "description": item.get("description"),
        "message": item.get("message"),
        "link": item.get("link"),
        "display_link": item.get("display_link"),
        "call_to_action": item.get("call_to_action") or "",
        "url_tags": item.get("url_tags"),
        "instagram_user_id": str(item.get("instagram_user_id") or "").strip() or None,
    })
    if kind == "image" and not (creative.get("path") or creative.get("image_hash")):
        raise ValueError(f"第 {index} 个创意是图片广告，需要本地图片路径或 image_hash")
    if kind == "video" and not (creative.get("path") or creative.get("video_id")):
        raise ValueError(f"第 {index} 个创意是视频广告，需要本地视频路径或 video_id")
    if kind == "post" and not creative.get("post_id"):
        raise ValueError(f"第 {index} 个创意是现有帖子，需要帖子编号（主页编号_帖子编号）")
    return creative


def _normalize_targets(value: Any, field: str) -> list[dict[str, Any]]:
    """Normalize detail-targeting / audience entries into [{id, name?}] with numeric ids."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    if value in (None, ""):
        return out
    if not isinstance(value, list):
        raise ValueError(f"{field} 必须是数组")
    for raw in value:
        if isinstance(raw, dict):
            tid = str(raw.get("id") or "").strip()
            name = str(raw.get("name") or "").strip()
        else:
            tid = str(raw or "").strip()
            name = ""
        if not tid:
            continue
        if not tid.isdigit():
            raise ValueError(f"{field} 的 ID 必须是数字：{tid}")
        if tid in seen:
            continue
        seen.add(tid)
        out.append({"id": tid, **({"name": name} if name else {})})
    return out


def _normalize_attribution(value: Any) -> list[dict[str, Any]]:
    if value in (None, "", []):
        return []
    if not isinstance(value, list):
        raise ValueError("归因窗口格式错误")
    out: list[dict[str, Any]] = []
    for row in value:
        if not isinstance(row, dict):
            raise ValueError("归因窗口格式错误")
        etype = str(row.get("event_type") or "").strip()
        try:
            days = int(row.get("window_days"))
        except (TypeError, ValueError) as exc:
            raise ValueError("归因窗口天数必须是整数") from exc
        if (etype, days) not in ATTRIBUTION_PAIRS:
            raise ValueError(f"不支持的归因窗口：{etype}/{days} 天")
        if {"event_type": etype, "window_days": days} not in out:
            out.append({"event_type": etype, "window_days": days})
    return out


def form_to_task(form: dict[str, Any], *, fallback_account: str = "", fallback_page: str = "") -> dict[str, Any]:
    if not isinstance(form, dict):
        raise ValueError("form 必须是对象")

    name = str(form.get("name") or "").strip() or "未命名任务"
    account_id = str(form.get("account_id") or fallback_account or "").strip()
    if not account_id:
        raise ValueError("请先填写广告账户 ID（或在设置中配置默认账户）")
    page_id = str(form.get("page_id") or fallback_page or "").strip()

    targeting_in = form.get("targeting") or {}
    countries = targeting_in.get("countries") or []
    if not isinstance(countries, list) or not countries:
        raise ValueError("投放地区至少选择一个国家/地区")

    age_range = targeting_in.get("age_range") or [18, 65]
    age_min = _as_int(age_range[0] if len(age_range) > 0 else 18, "年龄下限", minimum=13)
    age_max = _as_int(age_range[1] if len(age_range) > 1 else 65, "年龄上限", minimum=age_min)
    if age_max < age_min:
        raise ValueError("年龄上限不能小于下限")

    budget_in = form.get("budget") or {}
    strategy = budget_in.get("strategy") or "adset"
    if strategy not in {"campaign", "adset"}:
        raise ValueError("预算策略只能是 campaign 或 adset")
    budget_type = str(budget_in.get("budget_type") or "daily")
    if budget_type not in BUDGET_TYPES:
        raise ValueError("预算周期只能是 daily（日预算）或 lifetime（总预算）")
    budget: dict[str, Any] = {"strategy": strategy, "budget_type": budget_type}
    if strategy == "campaign":
        budget["campaign_budget"] = _as_int(budget_in.get("campaign_budget"), "系列预算", minimum=1)
    else:
        budget["adset_budget"] = _as_int(budget_in.get("adset_budget"), "每组预算", minimum=1)
    if budget_in.get("adset_spend_limit") not in (None, ""):
        budget["adset_spend_limit"] = _as_int(budget_in.get("adset_spend_limit"), "每组限额", minimum=1)
    spend_cap = form.get("spend_cap")
    if spend_cap in (None, ""):
        spend_cap = budget_in.get("spend_cap")
    if spend_cap not in (None, ""):
        budget["spend_cap"] = _as_int(spend_cap, "系列花费上限", minimum=1)

    bid_strategy = budget_in.get("bid_strategy") or "LOWEST_COST_WITHOUT_CAP"
    if bid_strategy not in BID_STRATEGIES:
        raise ValueError(f"不支持的竞价策略：{bid_strategy}")
    budget["bid_strategy"] = bid_strategy
    if bid_strategy in {"COST_CAP", "LOWEST_COST_WITH_BID_CAP"}:
        budget["bid_amount"] = _as_int(budget_in.get("bid_amount"), "竞价金额", minimum=1)
    if bid_strategy == "LOWEST_COST_WITH_MIN_ROAS":
        roas = _as_float(budget_in.get("roas_target"))
        if not roas or roas <= 0:
            raise ValueError("回报目标必须大于 0")
        budget["roas_target"] = roas

    pacing_in = budget_in.get("pacing_type") or "standard"
    if pacing_in == "accelerated":
        pacing_in = "no_pacing"  # normalize legacy label
    if pacing_in not in ("standard", "no_pacing"):
        raise ValueError(f"不支持的投放类型：{pacing_in}")
    pacing = pacing_in
    budget["pacing_type"] = pacing
    if pacing == "no_pacing" and budget.get("adset_spend_limit"):
        # Graph rejects accelerated pacing combined with a per-adset spend cap.
        budget["adset_spend_limit"] = None
        budget["pacing_note"] = "已清除每组限额（加速投放不支持）"
    budget["start_time"] = budget_in.get("start_time")
    budget["end_time"] = budget_in.get("end_time")
    if budget_type == "lifetime":
        if not budget["start_time"] or not budget["end_time"]:
            raise ValueError("总预算（lifetime）需要填写开始时间与结束时间")
    budget["is_adset_budget_sharing_enabled"] = bool(budget_in.get("is_adset_budget_sharing_enabled"))

    # 分时排期（adset_schedule）：Graph 仅在总预算 + day_parting 时可用
    sched_in = budget_in.get("adset_schedule")
    if sched_in:
        if not isinstance(sched_in, dict):
            raise ValueError("分时排期格式错误")
        try:
            days = sorted({int(d) for d in (sched_in.get("days") or [])})
        except (TypeError, ValueError) as exc:
            raise ValueError("分时排期的投放日必须是 0–6 的整数（0=周日）") from exc
        if not days or any(d < 0 or d > 6 for d in days):
            raise ValueError("分时排期至少选择一天（0=周日 … 6=周六）")
        start_min = _as_int(sched_in.get("start_minute"), "排期开始时间", minimum=0, maximum=1439)
        end_min = _as_int(sched_in.get("end_minute"), "排期结束时间", minimum=1, maximum=1440)
        if end_min <= start_min:
            raise ValueError("排期结束时间必须晚于开始时间")
        if budget_type != "lifetime":
            raise ValueError("分时排期需要使用总预算（lifetime_budget）")
        budget["adset_schedule"] = {"days": days, "start_minute": start_min, "end_minute": end_min}

    # 频次控制（frequency_control_specs）
    fmax, fdays = budget_in.get("frequency_max"), budget_in.get("frequency_interval_days")
    if fmax not in (None, "") or fdays not in (None, ""):
        max_frequency = _as_int(fmax, "频次上限", minimum=1, maximum=90)
        interval_days = _as_int(fdays, "频次统计天数", minimum=1, maximum=90)
        budget["frequency_control"] = {"max_frequency": max_frequency, "interval_days": interval_days}

    advertiser_in = form.get("advertiser") or {}
    advertiser = {
        "is_add": bool(advertiser_in.get("is_add")),
        "advertiser_id": str(advertiser_in.get("advertiser_id") or "").strip(),
    }

    optimization_in = form.get("optimization") or {}
    performance_goal = optimization_in.get("performance_goal") or "MAXIMIZE_CONVERSIONS"
    if performance_goal not in {"MAXIMIZE_CONVERSIONS", "MAXIMIZE_VALUE"}:
        raise ValueError(f"不支持的成效目标：{performance_goal}")
    conversion_event = optimization_in.get("conversion_event") or "PURCHASE"
    optimization_goal = str(optimization_in.get("optimization_goal") or "").strip()
    if optimization_goal and optimization_goal not in OPTIMIZATION_GOALS:
        raise ValueError(f"不支持的优化目标：{optimization_goal}")
    if not optimization_goal:
        optimization_goal = "VALUE" if performance_goal == "MAXIMIZE_VALUE" else "OFFSITE_CONVERSIONS"
    attribution_spec = _normalize_attribution(optimization_in.get("attribution_spec"))
    optimization = _clean({
        "performance_goal": performance_goal,
        "optimization_goal": optimization_goal,
        "pixel_id": str(optimization_in.get("pixel_id") or "").strip(),
        "conversion_event": conversion_event,
        "custom_event_name": str(optimization_in.get("custom_event_name") or "").strip(),
    })
    if attribution_spec:
        optimization["attribution_spec"] = attribution_spec
    if optimization_goal in PIXEL_REQUIRED_GOALS and not optimization.get("pixel_id"):
        raise ValueError("转化/价值目标需要填写像素编号")
    if optimization.get("pixel_id") and conversion_event == "OTHER" and not optimization.get("custom_event_name"):
        raise ValueError("转化事件选择「其他」时需要填写自定义事件名")

    billing_event = form.get("billing_event") or "IMPRESSIONS"
    if billing_event not in BILLING_EVENTS:
        raise ValueError(f"不支持的计费事件：{billing_event}")

    special_ad_categories = []
    for item in form.get("special_ad_categories") or []:
        code = str(item or "").strip().upper()
        if not code or code == "NONE":
            continue
        if code not in SPECIAL_AD_CATEGORIES:
            raise ValueError(f"不支持的特殊广告类别：{code}")
        if code not in special_ad_categories:
            special_ad_categories.append(code)

    objective = form.get("objective") or "OUTCOME_SALES"

    custom_audiences = _normalize_targets(targeting_in.get("custom_audiences"), "自定义受众")
    excluded_custom_audiences = _normalize_targets(
        targeting_in.get("excluded_custom_audiences"), "排除自定义受众")
    overlap = {x["id"] for x in custom_audiences} & {x["id"] for x in excluded_custom_audiences}
    if overlap:
        raise ValueError("同一受众不能同时纳入和排除：" + "、".join(sorted(overlap)))
    interests = _normalize_targets(targeting_in.get("interests"), "兴趣")
    behaviors = _normalize_targets(targeting_in.get("behaviors"), "行为")

    excluded_countries: list[str] = []
    for raw in targeting_in.get("excluded_countries") or []:
        code = str(raw or "").strip().upper()
        if not code:
            continue
        if len(code) != 2 or not code.isalpha():
            raise ValueError(f"排除地区代码不合法：{code}（需为两位国家代码，如 US）")
        if code not in excluded_countries:
            excluded_countries.append(code)

    advantage = str(targeting_in.get("advantage_audience") or "").strip().lower()
    if advantage in ("default", "", "none"):
        advantage = ""
    if advantage not in ("", "on", "off"):
        raise ValueError("受众扩量只能是 on / off / 留空（跟随默认）")

    positions = targeting_in.get("positions") or {}
    targeting = {
        "countries": list(countries),
        "device_platforms": targeting_in.get("device_platforms") or "all",
        "user_os": targeting_in.get("user_os") or "all",
        "age_range": [age_min, age_max],
        "gender": targeting_in.get("gender") or "all",
        "locales": list(targeting_in.get("locales") or []),
        "publisher_platforms": list(targeting_in.get("publisher_platforms") or []),
        "positions": {k: list(v) for k, v in positions.items() if v},
        "excluded_positions": {k: list(v) for k, v in (targeting_in.get("excluded_positions") or {}).items() if v},
    }
    if excluded_countries:
        targeting["excluded_countries"] = excluded_countries
    if custom_audiences:
        targeting["custom_audiences"] = custom_audiences
    if excluded_custom_audiences:
        targeting["excluded_custom_audiences"] = excluded_custom_audiences
    if interests:
        targeting["interests"] = interests
    if behaviors:
        targeting["behaviors"] = behaviors
    if advantage:
        targeting["advantage_audience"] = advantage

    creatives_in = form.get("creatives") or []
    if not isinstance(creatives_in, list) or not creatives_in:
        raise ValueError("至少添加一个广告创意")
    creatives = [_normalize_creative(item, i + 1) for i, item in enumerate(creatives_in)]
    if not page_id:
        raise ValueError("请填写主页编号（图片/视频创意需要）")

    campaign_selection = form.get("campaign_selection") or "new"
    if campaign_selection not in {"new", "existing"}:
        raise ValueError("系列选择只能是 new 或 existing")
    existing_id = str(form.get("campaign_id") or "").strip()
    if campaign_selection == "existing" and not existing_id:
        raise ValueError("使用现有系列时需要填写系列编号")

    return _clean({
        "name": name,
        "account_id": account_id,
        "page_id": page_id,
        "status": form.get("status") or "PAUSED",
        "campaign_selection": campaign_selection,
        "campaign_id": existing_id if campaign_selection == "existing" else "",
        "campaign_name": str(form.get("campaign_name") or name).strip(),
        "series_count": _as_int(form.get("series_count") or 1, "系列条数", minimum=1),
        "adset_count": _as_int(form.get("adset_count") or 5, "广告组数量", minimum=1),
        "billing_event": billing_event,
        "campaign": {
            "objective": objective,
            "special_ad_categories": special_ad_categories,
            "buying_type": form.get("buying_type") or "AUCTION",
        },
        "budget": budget,
        "advertiser": advertiser,
        "optimization": optimization,
        "targeting": targeting,
        "creatives": creatives,
    })
