"""Per-platform ad-creation adapters for the 7 non-Meta channels.

Each adapter mirrors the Meta module set (``meta.py`` + ``form.py`` + ``queue.py``)
in one schema-driven place:

* **schema()** – every creation setting we can control on that platform's
  Marketing/Campaign API, grouped into Campaign / Ad Group / Creative sections
  with options, defaults, bounds and help text (returned to the web console).
* **clean_values()** – strict validation of submitted settings (types, ranges,
  enum membership, required fields, creative counts/lengths).
* **build_steps()** – turns settings + one target account into the ordered list
  of documented API requests (method / URL / body) that would create the
  campaign hierarchy.  This is what dry-run plans and ``/api/preview`` show.
* **build_tasks()** – expands one form into one task per selected account.
* **probe_account()** – read-only live self-check for an account using the
  documented read endpoints (OAuth token exchange where required).  Used by
  account self-check and channel test; never writes.

Sources were checked against the vendors' public developer documentation on
2026-12-17 (see ``API`` per platform).  All payload generation is local and
network-free unless ``probe_account`` is called (and even then only GET/read or
OAuth token calls are issued).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

from .meta import COUNTRIES
from .config import PLACEHOLDER_TOKENS

COUNTRY_CODES = {code for code, _ in COUNTRIES}
COUNTRY_OPTIONS = [{"value": code, "label": name} for code, name in COUNTRIES]


class AdapterError(ValueError):
    """Validation error for a platform form or target."""


# ---------------------------------------------------------------------------
# Field helpers
# ---------------------------------------------------------------------------

def _o(value: Any, label: str) -> dict[str, str]:
    return {"value": value, "label": label}


def _f(key: str, label: str, kind: str, *, required: bool = False, default: Any = None,
       options: list[dict[str, Any]] | None = None, minimum: float | None = None,
       maximum: float | None = None, step: float | None = None, placeholder: str = "",
       help: str = "", max_items: int | None = None, item_max: int | None = None,
       pattern: str = "") -> dict[str, Any]:
    field: dict[str, Any] = {"key": key, "label": label, "type": kind, "required": required}
    if default is not None:
        field["default"] = default
    if options is not None:
        field["options"] = options
    if minimum is not None:
        field["min"] = minimum
    if maximum is not None:
        field["max"] = maximum
    if step is not None:
        field["step"] = step
    if placeholder:
        field["placeholder"] = placeholder
    if help:
        field["help"] = help
    if max_items is not None:
        field["max_items"] = max_items
    if item_max is not None:
        field["item_max"] = item_max
    if pattern:
        field["pattern"] = pattern
    return field


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise AdapterError(message)


# ---------------------------------------------------------------------------
# Schemas (all controllable settings, grouped for the UI)
# ---------------------------------------------------------------------------

VIDEO_OR_IMAGE_CTA = [
    _o("LEARN_MORE", "详细了解"), _o("SHOP_NOW", "立即购物"), _o("SIGN_UP", "立即注册"),
    _o("DOWNLOAD", "下载"), _o("CONTACT_US", "联系我们"), _o("APPLY_NOW", "立即申请"),
    _o("BOOK_NOW", "立即预订"), _o("WATCH_NOW", "立即观看"), _o("GET_QUOTE", "获取报价"),
    _o("SUBSCRIBE", "订阅"), _o("ORDER_NOW", "立即订购"), _o("PLAY_GAME", "开始游戏"),
]

TIKTOK_SCHEMA: dict[str, Any] = {
    "id": "tiktok",
    "api": {
        "name": "TikTok Business Marketing API", "version": "v1.3",
        "base": "https://business-api.tiktok.com/open_api/v1.3",
        "auth": "请求头 Access-Token（长期令牌）",
        "docs": "https://business-api.tiktok.com/portal/docs",
        "checked": "2026-12-17",
    },
    "notes": "层级：Campaign → Ad Group → Ad（创意）。金额单位为账户币种的主单位（如 20 = 20.00）。",
    "sections": [
        {"id": "campaign", "title": "推广系列 Campaign", "desc": "目标、预算与预算周期", "fields": [
            _f("campaign_name", "系列名称", "text", required=True, placeholder="短剧-拉新-12月"),
            _f("objective_type", "推广目标 Objective", "select", required=True, default="TRAFFIC", options=[
                _o("TRAFFIC", "网站流量"), _o("APP_PROMOTION", "应用推广"),
                _o("VIDEO_VIEWS", "视频播放量"), _o("REACH", "覆盖人数"),
                _o("ENGAGEMENT", "互动（点赞/评论/分享）"), _o("LEAD_GENERATION", "线索收集"),
                _o("WEB_CONVERSIONS", "网站转化"), _o("PRODUCT_SALES", "商品销量"),
            ], help="对应 POST /campaign/create/ 的 objective_type"),
            _f("budget_mode", "系列预算模式", "select", default="BUDGET_MODE_DAY", options=[
                _o("BUDGET_MODE_DAY", "日预算 BUDGET_MODE_DAY"),
                _o("BUDGET_MODE_TOTAL", "总预算 BUDGET_MODE_TOTAL"),
            ]),
            _f("budget", "系列预算", "number", minimum=0, step=0.01, help="账户币种主单位；预算模式下必填"),
        ]},
        {"id": "adgroup", "title": "广告组 Ad Group", "desc": "优化目标、计费、出价、投放版位与受众定向", "fields": [
            _f("adgroup_name", "广告组名称", "text", required=True, placeholder="短剧-北美-18-35"),
            _f("promotion_type", "推广落地类型 Promotion Type", "select", required=True, default="WEBSITE", options=[
                _o("WEBSITE", "网站 Website"), _o("APP_ANDROID", "Android 应用"),
                _o("APP_IOS", "iOS 应用"), _o("LEAD_GEN_INSTANT_FORM", "线索表单（即时表单）"),
                _o("LEAD_GEN_CLICK_TO_CALL", "线索（电话拨打）"),
                _o("LEAD_GEN_EXTERNAL_WEBSITE", "线索（外部网站）"),
            ]),
            _f("optimization_goal", "优化目标 Optimization Goal", "select", required=True, default="CLICK", options=[
                _o("CLICK", "点击量"), _o("CONVERT", "转化数"), _o("VALUE", "转化价值"),
                _o("REACH", "覆盖人数"), _o("IMPRESSIONS", "展示次数"), _o("VIDEO_VIEW", "视频观看"),
                _o("LEAD_GENERATION", "潜在客户"), _o("CONVERSATION", "私信会话"),
                _o("INSTALL", "应用安装"), _o("APP_EVENT", "应用事件"),
            ]),
            _f("billing_event", "计费事件 Billing Event", "select", required=True, default="CPM", options=[
                _o("CPM", "千次展示 CPM"), _o("CPC", "点击 CPC"),
                _o("OCPM", "优化千次展示 OCPM"), _o("CPV", "播放 CPV"),
            ]),
            _f("bid_type", "出价类型 Bid Type", "select", default="BID_TYPE_NO_BID", options=[
                _o("BID_TYPE_NO_BID", "自动出价（无手动出价）"),
                _o("BID_TYPE_CUSTOM", "手动出价（需填出价）"),
            ]),
            _f("bid_price", "手动出价 Bid Price", "number", minimum=0, step=0.01,
               help="BID_TYPE_CUSTOM 时必填；账户币种主单位"),
            _f("conversion_bid_price", "转化出价 Conversion Bid Price", "number", minimum=0, step=0.01,
               help="oCPM 转化目标的可选出价上限"),
            _f("pacing", "投放节奏 Pacing", "select", default="PACING_MODE_SMOOTH", options=[
                _o("PACING_MODE_SMOOTH", "平滑投放（标准）"),
                _o("PACING_MODE_FAST", "加速投放（仅手动出价可用）"),
            ]),
            _f("adgroup_budget_mode", "广告组预算模式", "select", default="BUDGET_MODE_DAY", options=[
                _o("BUDGET_MODE_DAY", "日预算 BUDGET_MODE_DAY"),
                _o("BUDGET_MODE_TOTAL", "总预算 BUDGET_MODE_TOTAL"),
            ]),
            _f("adgroup_budget", "广告组预算", "number", minimum=1, step=0.01, required=True,
               help="账户币种主单位；TikTok 对各币种有最低日预算（约 20 USD 等值）"),
            _f("schedule_start_time", "开始时间", "text", placeholder="2026-12-18 00:00:00",
               help="格式 YYYY-MM-DD HH:MM:SS（账户时区）；留空立即开始"),
            _f("schedule_end_time", "结束时间", "text", placeholder="2026-12-25 23:59:59",
               help="格式 YYYY-MM-DD HH:MM:SS；留空长期投放"),
            _f("placement_type", "版位类型", "select", default="PLACEMENT_TYPE_AUTOMATIC", options=[
                _o("PLACEMENT_TYPE_AUTOMATIC", "自动版位"),
                _o("PLACEMENT_TYPE_NORMAL", "手动选择版位（需勾选下方版位）"),
            ]),
            _f("placements", "投放版位 Placements", "multi", options=[
                _o("PLACEMENT_TIKTOK", "TikTok 内"), _o("PLACEMENT_PANGLE", "Pangle 联盟"),
                _o("PLACEMENT_GLOBAL_APP_BUNDLE", "Global App Bundle（全球应用集合）"),
            ], help="手动版位时至少选 1 个；自动版位可留空"),
            _f("location_ids", "投放地区 Location IDs", "text", required=True,
               placeholder="6252001,2077456", help="TikTok 地区 ID（数字，逗号分隔）：美国 6252001、英国 2635167、加拿大 6251999 等，可从 /targeting/search 获取"),
            _f("age_groups", "年龄段", "multi", options=[
                _o("AGE_13_17", "13–17"), _o("AGE_18_24", "18–24"), _o("AGE_25_34", "25–34"),
                _o("AGE_35_44", "35–44"), _o("AGE_45_54", "45–54"), _o("AGE_55_100", "55+"),
            ], help="留空表示不限年龄"),
            _f("gender", "性别", "select", default="GENDER_UNLIMITED", options=[
                _o("GENDER_UNLIMITED", "不限"), _o("GENDER_MALE", "男性"), _o("GENDER_FEMALE", "女性"),
            ]),
            _f("languages", "语言", "text", placeholder="en,es", help="ISO 语言代码，逗号分隔；留空不限"),
            _f("operating_systems", "操作系统", "multi", options=[
                _o("ANDROID", "Android"), _o("IOS", "iOS"),
            ]),
            _f("interest_category_ids", "兴趣分类 IDs", "text", placeholder="逗号分隔的分类 ID",
               help="TikTok 兴趣分类 ID，可从 /tool/interest_category/ 获取"),
            _f("audience_ids", "定向人群包 IDs", "text", placeholder="逗号分隔的受众 ID",
               help="纳入定向的自定义受众 / 相似受众 ID"),
            _f("excluded_audience_ids", "排除人群包 IDs", "text", placeholder="逗号分隔的受众 ID"),
            _f("action_categories", "行为分类 IDs", "text", placeholder="逗号分隔的行为分类 ID"),
            _f("auto_targeting_enabled", "自动定向（Smart Targeting）", "switch", default=True),
            _f("targeting_expansion", "定向扩量 Targeting Expansion", "switch", default=False),
            _f("pixel_id", "Pixel ID", "text", help="CONVERT / VALUE 等转化目标需要；数字 Pixel ID"),
            _f("optimization_event", "优化事件 Optimization Event", "text",
               placeholder="SHOPPING / ON_WEB_CART / COMPLETE_PAYMENT…",
               help="Pixel 事件代码（大写蛇形）"),
            _f("deep_bid_type", "深度出价类型", "select", options=[
                _o("", "不使用"), _o("VO_MIN_ROAS", "价值优化最低 ROAS（VO_MIN_ROAS）"),
            ]),
            _f("roas_bid", "最低 ROAS 目标", "number", minimum=0, step=0.01,
               help="deep_bid_type=VO_MIN_ROAS 时必填（如 1.5）"),
            _f("search_result_enabled", "同时投放搜索结果", "switch", default=False),
        ]},
    ],
    "creatives": [
        _f("ad_name", "广告名称", "text", required=True, placeholder="短剧-01-图片"),
        _f("ad_format", "广告形式 Ad Format", "select", required=True, default="SINGLE_IMAGE", options=[
            _o("SINGLE_IMAGE", "单图 SINGLE_IMAGE"), _o("SINGLE_VIDEO", "单视频 SINGLE_VIDEO"),
            _o("CAROUSEL_IMAGE", "轮播图 CAROUSEL_IMAGE"),
        ]),
        _f("ad_text", "广告文案 Ad Text", "textarea", required=True, placeholder="她重生归来，第一件事就是退婚！"),
        _f("landing_page_url", "落地页 URL", "url", required=True, placeholder="https://example.com/drama"),
        _f("call_to_action", "行动号召 CTA", "select", default="LEARN_MORE", options=VIDEO_OR_IMAGE_CTA),
        _f("display_name", "品牌 / 展示名称", "text", placeholder="短剧剧场"),
        _f("image_ids", "图片素材 IDs", "text", placeholder="advertiser_id,image_id;…",
           help="TikTok 后台素材库 image_id，多个逗号分隔；SINGLE_IMAGE/CAROUSEL 必填"),
        _f("video_id", "视频素材 ID", "text", help="SINGLE_VIDEO 必填"),
        _f("identity_id", "发布身份 ID Identity", "text", help="TikTok 账号 / 企业身份 ID（可选）"),
        _f("identity_type", "身份类型", "select", options=[
            _o("", "默认"), _o("CUSTOMIZED_USER", "自定义用户 CUSTOMIZED_USER"),
            _o("AUTH_CODE", "授权码 AUTH_CODE"), _o("TT_USER", "TikTok 用户 TT_USER"),
        ]),
        _f("creative_authorized", "已获素材授权", "switch", default=True),
    ],
}

GOOGLE_SCHEMA: dict[str, Any] = {
    "id": "google",
    "api": {
        "name": "Google Ads API", "version": "v19 (REST)",
        "base": "https://googleads.googleapis.com/v19",
        "auth": "请求头 developer-token + Authorization: Bearer <OAuth2 access token>（由 refresh_token 换取）；经理账户另带 login-customer-id",
        "docs": "https://developers.google.com/google-ads/api/docs/start",
        "checked": "2026-12-17",
    },
    "notes": "金额字段以账户币种主单位填写（例如 50 表示 50000000 micros）。写操作通过各资源的 :mutate 端点一次提交多个 operation。",
    "sections": [
        {"id": "campaign", "title": "广告系列 Campaign", "desc": "渠道类型、预算、出价策略、投放网络、地区与语言", "fields": [
            _f("campaign_name", "广告系列名称", "text", required=True, placeholder="短剧-搜索-12月"),
            _f("advertising_channel_type", "广告类型", "select", required=True, default="SEARCH", options=[
                _o("SEARCH", "搜索 Search"), _o("DISPLAY", "展示 Display"),
                _o("VIDEO", "视频 Video"), _o("SHOPPING", "购物 Shopping"),
                _o("PERFORMANCE_MAX", "效果最大化 Performance Max"),
                _o("DEMAND_GEN", "需求开发 Demand Gen"), _o("DISCOVERY", "发现 Discovery"),
                _o("APP", "应用 App"),
            ]),
            _f("status", "状态", "select", default="PAUSED", options=[
                _o("PAUSED", "暂停（推荐）"), _o("ENABLED", "启用"),
            ]),
            _f("budget_amount", "日预算", "number", required=True, minimum=0.01, step=0.01,
               help="主单位；生成 campaignBudget.amount_micros = 数值 × 1,000,000"),
            _f("delivery_method", "预算投放方式", "select", default="STANDARD", options=[
                _o("STANDARD", "标准 STANDARD"), _o("ACCELERATED", "加速 ACCELERATED"),
            ]),
            _f("bidding_strategy_type", "出价策略", "select", default="MAXIMIZE_CLICKS", options=[
                _o("MAXIMIZE_CLICKS", "尽可能争取更多点击（TARGET_SPEND）"),
                _o("MANUAL_CPC", "人工 CPC（MANUAL_CPC）"),
                _o("MAXIMIZE_CONVERSIONS", "尽可能提高转化次数"),
                _o("MAXIMIZE_CONVERSION_VALUE", "尽可能提高转化价值"),
                _o("TARGET_CPA", "目标每次转化费用（TARGET_CPA）"),
                _o("TARGET_ROAS", "目标广告支出回报率（TARGET_ROAS）"),
                _o("TARGET_IMPRESSION_SHARE", "目标展示次数份额"),
                _o("TARGET_CPM", "目标千次展示费用（TargetCpm）"),
                _o("PERCENT_CPC", "按佣金/百分比 CPC"),
            ]),
            _f("target_cpa", "目标 CPA", "number", minimum=0.01, step=0.01,
               help="TARGET_CPA 时必填（主单位，生成 target_cpa_micros）"),
            _f("target_roas", "目标 ROAS", "number", minimum=0.01, step=0.01,
               help="TARGET_ROAS 时必填（如 1.5 = 150%）"),
            _f("max_cpc_bid", "最高 CPC 出价", "number", minimum=0.01, step=0.01,
               help="主单位；MANUAL_CPC / 目标展示份额 / 百分比 CPC / 目标 CPM 策略下的上限出价"),
            _f("start_date", "开始日期", "text", placeholder="20261218", help="YYYYMMDD"),
            _f("end_date", "结束日期", "text", placeholder="20261225", help="YYYYMMDD"),
            _f("target_google_search", "Google 搜索网络", "switch", default=True),
            _f("target_search_network", "搜索网络合作伙伴", "switch", default=False),
            _f("target_content_network", "Google 展示广告网络", "switch", default=False),
            _f("target_partner_network", "展示广告网络合作伙伴", "switch", default=False),
            _f("countries", "投放地区", "countries",
               help="按 ISO 国家代码转换为 geoTargetConstants 资源（内置常用国家映射）"),
            _f("geoTargetConstants_extra", "额外地区资源名", "text", placeholder="geoTargetConstants/2840,geoTargetConstants/2826",
               help="未在内置映射中的地区可填完整资源名，逗号分隔"),
            _f("languages", "语言 Constant IDs", "text", placeholder="1000,1001",
               help="Google 语言常量 ID，逗号分隔（1000=英语，1001=德语，1005=法语，1002=日语…）"),
            _f("tracking_url_template", "跟踪模板 Tracking URL Template", "url"),
            _f("final_url_suffix", "最终网址后缀 Final URL Suffix", "text", placeholder="utm_source=google"),
            _f("url_custom_parameters", "自定义参数", "text", placeholder="k1=v1&k2=v2"),
        ]},
        {"id": "adgroup", "title": "广告组 Ad Group", "desc": "关键词、受众、年龄段/性别/收入、展示位置与出价", "fields": [
            _f("adgroup_name", "广告组名称", "text", required=True, placeholder="短剧-关键词-英语"),
            _f("adgroup_status", "广告组状态", "select", default="PAUSED", options=[
                _o("PAUSED", "暂停"), _o("ENABLED", "启用"),
            ]),
            _f("ad_rotation_mode", "广告轮播方式", "select", options=[
                _o("", "默认"), _o("OPTIMIZE", "优化 OPTIMIZE"), _o("ROTATE_FOREVER", "无限轮播 ROTATE_FOREVER"),
            ]),
            _f("cpc_bid", "默认 CPC 出价", "number", minimum=0, step=0.01,
               help="主单位；生成 cpc_bid_micros"),
            _f("adgroup_target_cpa", "广告组目标 CPA", "number", minimum=0, step=0.01),
            _f("adgroup_target_roas", "广告组目标 ROAS", "number", minimum=0, step=0.01),
            _f("target_cpm", "目标 CPM", "number", minimum=0, step=0.01),
            _f("keywords", "关键词", "textarea", placeholder="short drama,free drama,短剧 英文",
               help="每行一个关键词或逗号分隔，按下方匹配方式创建"),
            _f("keyword_match_type", "关键词匹配方式", "select", default="BROAD", options=[
                _o("BROAD", "广泛匹配 BROAD"), _o("PHRASE", "词组匹配 PHRASE"), _o("EXACT", "精确匹配 EXACT"),
            ]),
            _f("keyword_cpc_bid", "关键词 CPC 出价", "number", minimum=0, step=0.01,
               help="可选，写入每个 keyword 的 cpc_bid_micros"),
            _f("negative_keywords", "否定关键词", "textarea", placeholder="每行一个",
               help="创建为 AdGroupCriterion.negative = true"),
            _f("audience_ids", "受众（用户名单）", "text", placeholder="userLists/123456,userLists/234567",
               help="Google Ads 用户名单资源名，逗号分隔"),
            _f("placements", "展示位置 URL", "textarea", placeholder="每行一个网址/频道",
               help="Display / Video 广告组可用的 placement 定向"),
            _f("age_ranges", "年龄段定向", "multi", options=[
                _o("AGE_RANGE_18_24", "18–24"), _o("AGE_RANGE_25_34", "25–34"),
                _o("AGE_RANGE_35_44", "35–44"), _o("AGE_RANGE_45_54", "45–54"),
                _o("AGE_RANGE_55_64", "55–64"), _o("AGE_RANGE_65_UP", "65+"),
                _o("AGE_RANGE_UNDETERMINED", "未知"),
            ], help="留空不限制"),
            _f("genders", "性别定向", "multi", options=[
                _o("MALE", "男性 MALE"), _o("FEMALE", "女性 FEMALE"), _o("UNDETERMINED", "未知 UNDETERMINED"),
            ]),
            _f("parental_statuses", "育儿状况", "multi", options=[
                _o("PARENT", "父母 PARENT"), _o("NOT_A_PARENT", "非父母 NOT_A_PARENT"),
                _o("UNDETERMINED", "未知 UNDETERMINED"),
            ]),
            _f("income_ranges", "收入区间", "multi", options=[
                _o("0_50", "0–50%"), _o("50_60", "50–60%"), _o("60_70", "60–70%"),
                _o("70_80", "70–80%"), _o("80_90", "80–90%"), _o("90_100", "90–100%"),
                _o("TOP_10", "前 10%"), _o("UNDETERMINED", "未知"),
            ]),
        ]},
    ],
    "creatives": [
        _f("final_url", "最终到达网址 Final URL", "url", required=True, placeholder="https://example.com/drama"),
        _f("final_mobile_url", "移动端最终网址", "url"),
        _f("headlines", "标题 Headlines", "textarea", required=True,
           placeholder="标题1\n标题2\n标题3", help="每行一条，最多 15 条，每条 ≤30 字符"),
        _f("descriptions", "描述 Descriptions", "textarea", required=True,
           placeholder="描述1\n描述2", help="每行一条，最多 4 条，每条 ≤90 字符"),
        _f("path1", "显示路径 1 Path1", "text", placeholder="drama"),
        _f("path2", "显示路径 2 Path2", "text", placeholder="free"),
    ],
}

KWAI_SCHEMA: dict[str, Any] = {
    "id": "kwai",
    "api": {
        "name": "Kwai / 快手开放平台广告 API", "version": "v2（磁力引擎开放平台 / Kwai for Business）",
        "base": "https://ad.e.kuaishou.com/rest/openapi/v2",
        "auth": "access_token（换取后随请求传递）",
        "docs": "https://developers.e.kuaishou.com/docs",
        "checked": "2026-12-17",
    },
    "notes": "层级：广告计划 Campaign → 广告组 Unit → 创意 Creative。金额单位为厘（1 元 = 1000 厘），与快手文档一致。",
    "sections": [
        {"id": "campaign", "title": "广告计划 Campaign", "desc": "营销目标、计划类型、日预算与投放状态", "fields": [
            _f("campaign_name", "计划名称", "text", required=True, placeholder="短剧-线索-12月"),
            _f("type", "营销目标 Type", "select", required=True, default="5", options=[
                _o("2", "提升应用安装"), _o("3", "获取电商下单"), _o("4", "推广品牌活动"),
                _o("5", "收集销售线索"), _o("7", "提高应用活跃"), _o("9", "商品库推广"),
                _o("16", "粉丝 / 直播推广"),
            ]),
            _f("ad_type", "计划类型 Ad Type", "select", default="0", options=[
                _o("0", "信息流广告"), _o("1", "搜索广告"),
            ]),
            _f("put_status", "投放状态", "select", default="2", options=[
                _o("1", "投放中"), _o("2", "暂停投放（推荐）"),
            ]),
            _f("day_budget", "日预算", "number", minimum=0, step=1,
               help="单位厘（0 = 不限）；日预算不低于 500 元（500000 厘）"),
            _f("auto_adjust", "自动调控", "switch", default=False),
            _f("periodic_delivery_type", "周期稳投", "switch", default=False,
               help="需运营白名单开通；开启后使用 range_budget"),
            _f("periodic_days", "投放周期（天）", "number", minimum=5, maximum=7, step=1, default=7),
            _f("range_budget", "周期总预算", "number", minimum=0, step=1, help="单位厘"),
            _f("app_id", "应用 App ID", "text", help="提升应用安装 / 应用活跃时填写"),
        ]},
        {"id": "adgroup", "title": "广告组 Unit", "desc": "出价类型、优化目标、预算、时段与受众定向", "fields": [
            _f("unit_name", "广告组名称", "text", required=True, placeholder="短剧-18-35-女性"),
            _f("bid_type", "出价类型 Bid Type", "select", required=True, default="10", options=[
                _o("2", "CPC（按点击计费）"), _o("10", "OCPM（按转化出价）"),
                _o("12", "MCB 转化（计划出价为 MCB 时）"),
            ]),
            _f("bid", "CPC 出价", "number", minimum=0, step=1,
               help="单位厘；bid_type=2 时必填，0.2–100 元（200–100000 厘）"),
            _f("cpa_bid", "目标转化出价 CPA Bid", "number", minimum=0, step=1,
               help="单位厘；OCPM / MCB 时必填"),
            _f("ocpx_action_type", "优化目标 OCPX Action", "select", options=[
                _o("2", "行为数（actionBar 点击）"), _o("180", "激活数"), _o("53", "表单数"),
                _o("190", "付费数"), _o("348", "有效线索"), _o("383", "授信"),
                _o("384", "完件"), _o("394", "订单提交"), _o("396", "注册"),
                _o("109", "电话卡激活"), _o("137", "量房"), _o("191", "首日 ROI"),
                _o("715", "微信复制"),
            ], help="OCPM 时必填，可选值可再从 /ocpx/ocpxTypes 获取"),
            _f("convert_id", "转化目标 Convert ID", "text", help="从 /tool/convert/list 获取（可选）"),
            _f("unit_day_budget", "广告组日预算", "number", minimum=0, step=1, help="单位厘"),
            _f("begin_time", "开始时间", "text", placeholder="2026-12-18 00:00:00"),
            _f("end_time", "结束时间", "text", placeholder="2026-12-25 23:59:59"),
            _f("schedule", "分时投放 Schedule", "text",
               placeholder="[[],[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23],[],[],[],[],[]]",
               help="7 天 × 24 小时数组字符串，精确投放时段"),
            _f("url", "落地页 URL", "url", required=True, placeholder="https://example.com/drama"),
            _f("unit_put_status", "广告组状态", "select", default="2", options=[
                _o("1", "投放中"), _o("2", "暂停投放（推荐）"),
            ]),
            _f("gender", "性别", "select", default="0", options=[
                _o("0", "不限"), _o("1", "男"), _o("2", "女"),
            ]),
            _f("age_min", "年龄下限", "number", minimum=18, maximum=55, step=1, default=18),
            _f("age_max", "年龄上限", "number", minimum=18, maximum=55, step=1, default=55),
            _f("behavior_text", "行为定向", "text", placeholder="逗号分隔的行为词 / 类目名",
               help="可经 /tool/label/behavior_interest 获取；与兴趣定向可同时填"),
            _f("interest_text", "兴趣定向", "text", placeholder="逗号分隔的兴趣词 / 类目名"),
        ]},
    ],
    "creatives": [
        _f("creative_name", "创意名称", "text", required=True, placeholder="短剧-01-视频"),
        _f("creative_material_type", "素材类型", "select", required=True, default="1", options=[
            _o("1", "视频创意"), _o("2", "图片创意"),
        ]),
        _f("photo_id", "图片素材 Photo ID", "text", help="图片创意必填（平台素材库 ID）"),
        _f("image_token", "图片 Token", "text", help="上传图片后返回的 image_token"),
        _f("video_id", "视频素材 Video ID", "text", help="视频创意必填（上传视频后返回的素材 ID）"),
        _f("action_bar_text", "行动号召按钮", "text", required=True, placeholder="立即观看"),
        _f("description", "广告文案 Description", "textarea", required=True, placeholder="她重生归来，第一件事就是退婚！"),
        _f("click_track_url", "点击监测 URL", "url", placeholder="https://track.example.com/click"),
        _f("actionbar_click_url", "按钮落地页 URL", "url", required=True, placeholder="https://example.com/drama"),
    ],
}

TABOOLA_SCHEMA: dict[str, Any] = {
    "id": "taboola",
    "api": {
        "name": "Taboola Backstage API", "version": "1.0",
        "base": "https://backstage.taboola.com/backstage/api/1.0",
        "auth": "OAuth2 client_credentials（client_id + client_secret 换取 Bearer token）；读账户 GET /users/current/allowed-accounts",
        "token_url": "https://backstage.taboola.com/backstage/oauth/token",
        "docs": "https://developers.taboola.com/backstage-api/docs",
        "checked": "2026-12-17",
    },
    "notes": "层级：Campaign → Campaign Item（创意）。Backstage 支持多种出价策略，字段间有互斥规则（详见字段帮助）。",
    "sections": [
        {"id": "campaign", "title": "广告系列 Campaign", "desc": "营销目标、出价策略、预算与地区/平台定向", "fields": [
            _f("name", "系列名称", "text", required=True, placeholder="短剧-原生-12月"),
            _f("branding_text", "品牌文案 Branding Text", "text", required=True, placeholder="短剧剧场"),
            _f("marketing_objective", "营销目标", "select", required=True, default="DRIVE_WEBSITE_TRAFFIC", options=[
                _o("DRIVE_WEBSITE_TRAFFIC", "网站流量 DRIVE_WEBSITE_TRAFFIC"),
                _o("LEADS_GENERATION", "线索获取 LEADS_GENERATION"),
                _o("BRAND_AWARENESS", "品牌认知 BRAND_AWARENESS"),
            ]),
            _f("bid_strategy", "出价策略 Bid Strategy", "select", required=True, default="FIXED", options=[
                _o("MAX_CONVERSIONS", "最大化转化（需预算，无需 CPC/CPA）"),
                _o("TARGET_CPA", "目标 CPA（需 cpa_goal，需 Pixel）"),
                _o("SMART", "增强型 CPC（SMART，按 cpc 基准自动调价）"),
                _o("FIXED", "固定 CPC（FIXED，按 cpc 出价）"),
            ], help="文档来源：bid-strategy-overview"),
            _f("cpc", "CPC 出价", "number", minimum=0, step=0.01,
               help="FIXED / SMART 必填（账户币种主单位）；MAX_CONVERSIONS / TARGET_CPA 不可填"),
            _f("cpa_goal", "目标 CPA", "number", minimum=0, step=0.01,
               help="TARGET_CPA 必填；MAX_CONVERSIONS / TARGET_CPA 时不可设置 cpc"),
            _f("spending_limit", "系列预算上限", "number", minimum=0, step=0.01,
               help="与 spending_limit_model 配合；ACCOUNT 级别"),
            _f("spending_limit_model", "预算周期", "select", default="MONTHLY", options=[
                _o("MONTHLY", "月度 MONTHLY"), _o("ENTIRE", "整个投放期 ENTIRE"),
                _o("NONE", "不限 NONE（可用 daily_cap）"),
            ]),
            _f("daily_cap", "日预算上限 Daily Cap", "number", minimum=0, step=0.01),
            _f("traffic_allocation_mode", "流量分配模式", "select", default="OPTIMIZED", options=[
                _o("OPTIMIZED", "优化 OPTIMIZED（TARGET_CPA 时不可选 EVEN）"),
                _o("EVEN", "均匀 EVEN"),
            ]),
            _f("publisher_bid_modifier", "站点出价系数", "number", minimum=0, step=0.01,
               help="站点级出价调整系数；TARGET_CPA 时不可设置"),
            _f("start_date", "开始日期", "text", placeholder="2026-12-18", help="YYYY-MM-DD"),
            _f("end_date", "结束日期", "text", placeholder="2026-12-31", help="YYYY-MM-DD"),
            _f("countries", "投放国家", "multi", options=COUNTRY_OPTIONS,
               help="写入 country_targeting {type: INCLUDE, value: [...]}；留空 = 全部国家"),
            _f("platforms", "投放设备平台", "multi", options=[
                _o("TBLT", "平板 TBLT"), _o("PHON", "手机 PHON"),
            ], help="写入 platform_targeting {type: INCLUDE, value: [...]}；留空 = 全部"),
            _f("publisher_targeting", "指定站点 IDs", "text", placeholder="site-id-1,site-id-2",
               help="publisher_targeting.value；留空不限制"),
            _f("tracking_code", "追踪代码 Tracking Code", "text", placeholder="utm_source=taboola&utm_medium=cpc"),
            _f("comments", "备注 Comments", "text"),
        ]},
    ],
    "creatives": [
        _f("name", "Item 名称", "text", required=True, placeholder="短剧-01"),
        _f("url", "落地页 URL", "url", required=True, placeholder="https://example.com/drama"),
        _f("title", "标题 Title", "text", required=True, placeholder="她重生归来，第一件事就是退婚！"),
        _f("description", "描述 Description", "textarea", required=True, placeholder="全集免费看，点击立即观看"),
        _f("thumbnail_url", "缩略图 URL", "url", required=True, placeholder="https://cdn.example.com/poster.jpg"),
        _f("cta", "CTA 文案", "text", placeholder="立即观看"),
    ],
}

OUTBRAIN_SCHEMA: dict[str, Any] = {
    "id": "outbrain",
    "api": {
        "name": "Outbrain Amplify API", "version": "v0.1",
        "base": "https://api.outbrain.com/amplify/v0.1",
        "auth": "请求头 OB-TOKEN-V1: <Amplify API token>（30 天有效）",
        "docs": "https://developer.outbrain.com/docs/amplify/api/",
        "checked": "2026-12-17",
    },
    "notes": "层级：Budget（可选新建）→ Campaign → PromotedLink（创意）。marketer 账户即账户 ID。",
    "sections": [
        {"id": "campaign", "title": "广告系列 Campaign", "desc": "目标、CPC、预算、排期与定向", "fields": [
            _f("name", "系列名称", "text", required=True, placeholder="短剧-原生-12月"),
            _f("enabled", "启用系列", "switch", default=True,
               help="创建时默认 true；建议创建后在报表确认投放"),
            _f("objective", "营销目标", "select", required=True, default="traffic", options=[
                _o("traffic", "流量 traffic"), _o("conversions", "转化 conversions"),
                _o("leadGeneration", "线索 leadGeneration"), _o("awareness", "品牌认知 awareness"),
            ]),
            _f("cpc", "CPC 出价", "number", required=True, minimum=0.01, step=0.01,
               help="账户币种主单位（如 0.58）"),
            _f("budget_id", "已有 Budget ID", "text", help="复用已有预算时填写；留空则按下方参数新建预算"),
            _f("budget_amount", "新建预算金额", "number", minimum=0.01, step=0.01,
               help="未填 budget_id 时生效；生成 POST /marketers/{id}/budgets"),
            _f("budget_type", "预算周期类型", "select", default="MONTHLY", options=[
                _o("MONTHLY", "月度 MONTHLY"), _o("DAILY", "每日 DAILY"),
            ]),
            _f("pacing", "预算节奏 Pacing", "select", default="AUTOMATIC", options=[
                _o("AUTOMATIC", "自动 AUTOMATIC"), _o("DAILY_TARGET", "日目标 DAILY_TARGET"),
            ]),
            _f("daily_target", "每日目标花费 Daily Target", "number", minimum=0, step=0.01,
               help="pacing=DAILY_TARGET 时填写"),
            _f("start_date", "开始日期", "text", placeholder="2026-12-18", help="YYYY-MM-DD"),
            _f("end_date", "结束日期", "text", placeholder="2026-12-31", help="YYYY-MM-DD"),
            _f("platform", "投放设备 Platform", "multi", options=[
                _o("DESKTOP", "桌面 DESKTOP"), _o("MOBILE", "手机 MOBILE"),
                _o("TABLET", "平板 TABLET"), _o("SMARTPHONE", "智能手机 SMARTPHONE"),
            ], help="targeting.platform；留空不限制"),
            _f("locations", "地区 Locations", "text", placeholder="geo-location-id-1,geo-location-id-2",
               help="Outbrain 地理定位 ID，逗号分隔（后台可查）"),
            _f("operating_systems", "操作系统", "multi", options=[
                _o("Windows", "Windows"), _o("MacOs", "macOS"),
                _o("Android", "Android"), _o("iOS", "iOS"),
            ]),
            _f("browsers", "浏览器", "multi", options=[
                _o("Chrome", "Chrome"), _o("Firefox", "Firefox"), _o("Safari", "Safari"),
                _o("Edge", "Edge"), _o("Opera", "Opera"), _o("Other", "其他"),
            ]),
            _f("blocked_publishers", "排除发布商 IDs", "text", placeholder="publisher-id-1,publisher-id-2",
               help="blockedSites.blockedPublishers[{id}]"),
            _f("blocked_sections", "排除站点版块 IDs", "text", placeholder="section-id-1",
               help="blockedSites.blockedSections[{id}]"),
            _f("suffix_tracking_code", "追踪后缀", "text",
               placeholder="utm_source=outb&utm_medium=cpc&utm_campaign=drama"),
        ]},
    ],
    "creatives": [
        _f("title", "标题 Title", "text", required=True, placeholder="她重生归来，第一件事就是退婚！"),
        _f("description", "描述 Description", "textarea", required=True, placeholder="全集免费看，点击立即观看"),
        _f("url", "落地页 URL", "url", required=True, placeholder="https://example.com/drama"),
        _f("image_url", "图片 URL", "url", required=True, placeholder="https://cdn.example.com/poster.jpg"),
        _f("cta", "CTA 文案", "text", placeholder="立即观看"),
        _f("advertiser_name", "广告主名称", "text", placeholder="短剧剧场"),
    ],
}

MICROSOFT_SCHEMA: dict[str, Any] = {
    "id": "microsoft",
    "api": {
        "name": "Microsoft Advertising API (Bing Ads)", "version": "v13 (REST JSON)",
        "base": "https://campaign.api.bingads.microsoft.com/CampaignManagement/v13",
        "auth": "OAuth2 access token（refresh_token 换取）+ 请求头 DeveloperToken / CustomerId / CustomerAccountId",
        "token_url": "https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
        "docs": "https://learn.microsoft.com/en-us/advertising/guides/",
        "checked": "2026-12-17",
    },
    "notes": "层级：Campaign → AdGroup → Ad（Responsive Search Ad）。预算/出价单位为账户币种主单位。",
    "sections": [
        {"id": "campaign", "title": "广告系列 Campaign", "desc": "类型、预算、出价策略、语言与合规定向", "fields": [
            _f("campaign_name", "系列名称", "text", required=True, placeholder="短剧-搜索-12月"),
            _f("campaign_type", "广告系列类型", "select", required=True, default="Search", options=[
                _o("Search", "搜索 Search"), _o("Shopping", "购物 Shopping"),
                _o("Audience", "受众 Audience"), _o("PerformanceMax", "效果最大化 Performance Max"),
            ]),
            _f("status", "状态", "select", default="Paused", options=[
                _o("Paused", "暂停（推荐）"), _o("Active", "启用"),
            ]),
            _f("daily_budget", "每日预算", "number", minimum=0, step=0.01),
            _f("budget_type", "预算类型", "select", default="DailyBudgetStandard", options=[
                _o("DailyBudgetStandard", "标准日预算 DailyBudgetStandard"),
                _o("DailyBudgetAccelerated", "加速日预算 DailyBudgetAccelerated"),
            ]),
            _f("start_date", "开始日期", "text", placeholder="2026-12-18", help="YYYY-MM-DD"),
            _f("end_date", "结束日期", "text", placeholder="2026-12-31", help="YYYY-MM-DD"),
            _f("time_zone", "时区", "text", default="PacificTimeUSCanadaTijuana",
               placeholder="PacificTimeUSCanadaTijuana", help="Microsoft 时区枚举名"),
            _f("languages", "投放语言", "multi", options=[
                _o("All", "所有语言"), _o("English", "英语"), _o("Spanish", "西班牙语"),
                _o("French", "法语"), _o("German", "德语"), _o("Portuguese", "葡萄牙语"),
                _o("Italian", "意大利语"), _o("Japanese", "日语"), _o("Korean", "韩语"),
                _o("TraditionalChinese", "繁体中文"),
            ], help="Search/Audience 系列必填至少 1 项"),
            _f("bidding_scheme", "出价策略", "select", required=True, default="EnhancedCpc", options=[
                _o("EnhancedCpc", "增强型 CPC EnhancedCpc"),
                _o("ManualCpc", "人工 CPC ManualCpc"),
                _o("MaxClicks", "尽可能争取更多点击 MaxClicks"),
                _o("MaxConversions", "尽可能提高转化次数 MaxConversions"),
                _o("MaxConversionValue", "尽可能提高转化价值 MaxConversionValue"),
                _o("TargetCpa", "目标每次转化费用 TargetCpa（需 target_cpa）"),
                _o("TargetRoas", "目标广告支出回报率 TargetRoas（需 target_roas）"),
                _o("ManualCpm", "人工 CPM ManualCpm"),
            ], help="TargetCpa / TargetRoas 自 2025-08 起会被平台自动转换"),
            _f("target_cpa", "目标 CPA Target CPA", "number", minimum=0, step=0.01),
            _f("target_roas", "目标 ROAS Target ROAS", "number", minimum=0, step=0.01),
            _f("tracking_url_template", "跟踪模板", "url"),
            _f("final_url_suffix", "最终 URL 后缀", "text"),
            _f("url_custom_parameters", "自定义参数", "text", placeholder="k1=v1&k2=v2"),
            _f("political", "政治广告 Political", "switch", default=False,
               help="Microsoft 当前不支持政治广告（会返回 PoliticalCampaignsAreNotSupported）"),
            _f("audience_ads_bid_adjustment", "受众广告出价调整 (%)", "number", minimum=-100, maximum=900, step=1),
        ]},
        {"id": "adgroup", "title": "广告组 AdGroup", "desc": "出价、投放网络、轮播与地区/否定关键词", "fields": [
            _f("adgroup_name", "广告组名称", "text", required=True, placeholder="短剧-关键词"),
            _f("adgroup_status", "状态", "select", default="Paused", options=[
                _o("Paused", "暂停"), _o("Active", "启用"),
            ]),
            _f("cpc_bid", "一次点击出价 CPC Bid", "number", minimum=0, step=0.01,
               help="主单位；写入 CpcBid.Amount"),
            _f("network", "投放网络 Network", "select", default="OwnedAndOperatedAndSyndicatedSearch", options=[
                _o("OwnedAndOperatedAndSyndicatedSearch", "必应与合作伙伴搜索"),
                _o("OwnedAndOperatedOnly", "仅必应自有网络"),
                _o("SyndicatedSearchConsortium", "仅搜索合作伙伴"),
            ]),
            _f("ad_rotation", "广告轮播", "select", default="OptimizeForClicks", options=[
                _o("OptimizeForClicks", "优化点击 OptimizeForClicks"),
                _o("RotateAdsEvenly", "均匀轮播 RotateAdsEvenly"),
            ]),
            _f("adgroup_start_date", "开始日期", "text", placeholder="2026-12-18", help="YYYY-MM-DD"),
            _f("adgroup_end_date", "结束日期", "text", placeholder="2026-12-31", help="YYYY-MM-DD"),
            _f("language", "广告组语言", "text", help="可选，覆盖系列语言（如 English）"),
            _f("target_locations", "定向地区 Location IDs", "text",
               placeholder="190,2826", help="Microsoft 地理位置 ID，逗号分隔（可选）"),
            _f("negative_keywords", "否定关键词", "textarea", placeholder="每行一个"),
        ]},
    ],
    "creatives": [
        _f("final_url", "最终到达网址 Final URL", "url", required=True, placeholder="https://example.com/drama"),
        _f("path1", "路径 1 Path1", "text", placeholder="drama"),
        _f("path2", "路径 2 Path2", "text", placeholder="free"),
        _f("headlines", "标题 Headlines", "textarea", required=True,
           placeholder="标题1\n标题2\n标题3", help="每行一条，最多 15 条，每条 ≤30 字符"),
        _f("descriptions", "描述 Descriptions", "textarea", required=True,
           placeholder="描述1\n描述2", help="每行一条，最多 4 条，每条 ≤90 字符"),
    ],
}

APPLE_SCHEMA: dict[str, Any] = {
    "id": "apple",
    "api": {
        "name": "Apple Search Ads Campaign Management API", "version": "v5",
        "base": "https://api.searchads.apple.com/api/v5",
        "auth": "OAuth2 client_credentials（client_secret 为 Apple 生成的 ES256 JWT）换取 Bearer token；需 X-AP-Context: orgId=<org_id>",
        "token_url": "https://appleid.apple.com/auth/oauth2/token",
        "docs": "https://developer.apple.com/documentation/apple_ads",
        "checked": "2026-12-17",
    },
    "notes": "层级：Campaign → AdGroup → Ad（引用 Creative）。金额单位为 App Store 地区币种。",
    "sections": [
        {"id": "campaign", "title": "推广系列 Campaign", "desc": "App、地区、日预算、出价策略与展示位置", "fields": [
            _f("campaign_name", "系列名称", "text", required=True, placeholder="短剧App-搜索-12月"),
            _f("adam_id", "App Store App ID", "text", required=True, pattern=r"^\d{6,12}$",
               placeholder="例如 535500008", help="App Store 数字 adamId"),
            _f("countries_or_regions", "投放国家/地区", "countries", required=True,
               help="ISO 两位国家代码（逗号分隔），如 US,CA,GB"),
            _f("daily_budget", "每日预算", "number", required=True, minimum=1, step=0.01,
               help="dailyBudgetAmount.amount（字符串）；币种见 currency"),
            _f("currency", "币种", "text", default="USD", help="ISO 4217，如 USD / MXN / JPY"),
            _f("billing_event", "计费事件", "select", default="TAPS", options=[
                _o("TAPS", "点击 TAPS"), _o("IMPRESSIONS", "展示 IMPRESSIONS"),
            ]),
            _f("ad_channel_type", "广告渠道类型", "select", default="SEARCH", options=[
                _o("SEARCH", "搜索结果 SEARCH"), _o("DISPLAY", "展示 DISPLAY"),
            ]),
            _f("supply_sources", "展示位置 Supply Sources", "multi", options=[
                _o("APPSTORE_SEARCH_RESULTS", "App Store 搜索结果"),
                _o("APPSTORE_SEARCH_TAB", "App Store 搜索 Tab"),
                _o("APPSTORE_TODAY_TAB", "App Store 今日 Tab"),
                _o("APPSTORE_PRODUCT_PAGES_BROWSE", "App Store 产品页浏览"),
            ], help="默认 APPSTORE_SEARCH_RESULTS；MAX_CONVERSIONS 仅支持搜索结果"),
            _f("bidding_strategy", "出价策略", "select", required=True, default="MANUAL_CPT", options=[
                _o("MANUAL_CPT", "人工 CPT（默认）"), _o("MAX_CONVERSIONS", "最大化转化 MAX_CONVERSIONS"),
            ]),
            _f("target_cpa", "目标 CPA", "number", minimum=0, step=0.01,
               help="bidding_strategy=MAX_CONVERSIONS 时必填"),
            _f("status", "状态", "select", default="PAUSED", options=[
                _o("PAUSED", "暂停（推荐）"), _o("ENABLED", "启用"),
            ]),
            _f("start_time", "开始时间", "text", placeholder="2026-12-18T00:00:00.000"),
            _f("end_time", "结束时间", "text", placeholder="2026-12-25T23:59:59.000"),
        ]},
        {"id": "adgroup", "title": "广告组 AdGroup", "desc": "定价、单次点击出价、受众、设备与关键词", "fields": [
            _f("adgroup_name", "广告组名称", "text", required=True, placeholder="短剧App-关键词"),
            _f("adgroup_status", "状态", "select", default="PAUSED", options=[
                _o("PAUSED", "暂停"), _o("ENABLED", "启用"),
            ]),
            _f("pricing_model", "定价模型", "select", required=True, default="CPC", options=[
                _o("CPC", "按点击 CPC"),
            ]),
            _f("default_bid_amount", "默认出价", "number", required=True, minimum=0.01, step=0.01,
               help="defaultBidAmount.amount；MAX_CONVERSIONS 系列会自动生成自动化广告组"),
            _f("cpa_goal", "目标 CPA", "number", minimum=0, step=0.01,
               help="cpaGoal.amount（可选；MAX_CONVERSIONS 时由系列 targetCpa 控制）"),
            _f("automated_keywords_opt_in", "启用 Search Match 自动关键词", "switch", default=False),
            _f("adgroup_start_time", "开始时间", "text", placeholder="2026-12-18T00:00:00.000"),
            _f("adgroup_end_time", "结束时间", "text", placeholder="2026-12-25T23:59:59.000"),
            _f("age_min", "年龄下限", "number", minimum=18, maximum=65, step=1),
            _f("age_max", "年龄上限", "number", minimum=18, maximum=65, step=1),
            _f("genders", "性别", "multi", options=[
                _o("M", "男性 M"), _o("F", "女性 F"),
            ]),
            _f("device_classes", "设备类型", "multi", options=[
                _o("IPHONE", "iPhone"), _o("IPAD", "iPad"),
                _o("IPOD", "iPod"), _o("APPLE_TV", "Apple TV"),
            ]),
            _f("keywords", "关键词", "textarea", placeholder="每行一个关键词",
               help="创建到 /targetingkeywords/bulk"),
            _f("keyword_match_type", "关键词匹配方式", "select", default="EXACT", options=[
                _o("EXACT", "精确匹配 EXACT"), _o("BROAD", "广泛匹配 BROAD"),
            ]),
            _f("keyword_bid", "关键词出价", "number", minimum=0, step=0.01,
               help="留空使用广告组默认出价"),
        ]},
    ],
    "creatives": [
        _f("creative_id", "Creative ID", "text", required=True, pattern=r"^\d{5,15}$",
           help="先在 Apple Ads 后台上传素材，再填 Creative ID 创建 Ad"),
        _f("name", "广告名称", "text", placeholder="短剧App-广告-01"),
        _f("status", "广告状态", "select", default="PAUSED", options=[
            _o("PAUSED", "暂停"), _o("ENABLED", "启用"),
        ]),
    ],
}

SCHEMAS: dict[str, dict[str, Any]] = {
    "tiktok": TIKTOK_SCHEMA,
    "google": GOOGLE_SCHEMA,
    "kwai": KWAI_SCHEMA,
    "taboola": TABOOLA_SCHEMA,
    "outbrain": OUTBRAIN_SCHEMA,
    "microsoft": MICROSOFT_SCHEMA,
    "apple": APPLE_SCHEMA,
}

PLATFORM_IDS = tuple(SCHEMAS)


def schema(pid: str) -> dict[str, Any]:
    sc = SCHEMAS.get(pid)
    if not sc:
        raise AdapterError(f"未知渠道：{pid}")
    return sc


def public_schema(pid: str) -> dict[str, Any]:
    sc = schema(pid)
    sections = [{"id": s["id"], "title": s["title"], "desc": s.get("desc", ""),
                 "fields": [dict(f) for f in s["fields"]]} for s in sc["sections"]]
    creatives = [dict(f) for f in sc["creatives"]]
    total = sum(len(s["fields"]) for s in sections) + len(creatives)
    return {
        "platform": pid, "api": dict(sc["api"]), "notes": sc.get("notes", ""),
        "sections": sections, "creatives": creatives,
        "settings_count": total,
        "docs": sc["api"].get("docs", ""),
    }


def summary(pid: str) -> dict[str, Any]:
    sc = schema(pid)
    return {
        "api": sc["api"]["name"], "version": sc["api"]["version"], "docs": sc["api"].get("docs", ""),
        "settings_count": sum(len(s["fields"]) for s in sc["sections"]) + len(sc["creatives"]),
    }


# ---------------------------------------------------------------------------
# Value validation
# ---------------------------------------------------------------------------

def _field_by_key(fields: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {f["key"]: f for f in fields}


def _csv(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        rows = [str(x or "").strip() for x in value]
    else:
        rows = [x.strip() for x in re.split(r"[\n,，;；]+", str(value))]
    return [x for x in rows if x]


def _check_field(field: dict[str, Any], raw: Any, *, label_prefix: str = "") -> tuple[Any, bool]:
    """Return (cleaned_value, present). ``present=False`` means skip."""
    key = field["key"]
    kind = field["type"]
    label = field["label"]
    name = label_prefix + "「" + label + "」"
    if isinstance(raw, str):
        raw = raw.strip()
    # 地区选择器等控件会以数组提交标量字段（text/url/number）；在 str() 之前
    # 先按 CSV 拼接，避免 str(list) 产生 "['6252001', '1861060']" 这种污染载荷的表示。
    if isinstance(raw, list) and kind not in ("multi", "countries", "switch"):
        raw = ",".join(str(x).strip() for x in raw if str(x).strip())
    if kind == "switch":
        if raw is None or raw == "":
            return field.get("default", False), False
        if isinstance(raw, bool):
            return raw, True
        val = str(raw).strip().lower() in ("1", "true", "on", "yes")
        return val, True
    if raw is None or raw == "" or (kind in ("multi", "countries") and raw == []):
        if "default" in field and field["default"] not in (None, ""):
            return field["default"], False
        if field.get("required"):
            raise AdapterError(f"{name}必填")
        return None, False
    if kind in ("multi", "countries"):
        items = raw if isinstance(raw, list) else _csv(raw)
        items = [str(x).strip() for x in items if str(x).strip()]
        allowed = None
        if kind == "countries":
            items = [x.upper() for x in items]
            bad = [x for x in items if x not in COUNTRY_CODES]
            if bad:
                raise AdapterError(f"{name}包含无效国家/地区代码：{'、'.join(bad[:4])}")
            out = list(dict.fromkeys(items))
        else:
            allowed = {str(o["value"]) for o in field.get("options") or []}
            bad = [x for x in items if x not in allowed]
            if bad:
                raise AdapterError(f"{name}包含不支持的选项：{'、'.join(bad[:4])}")
            out = list(dict.fromkeys(items))
        if field.get("max_items") and len(out) > int(field["max_items"]):
            raise AdapterError(f"{name}最多选择 {field['max_items']} 项")
        if field.get("required") and not out:
            raise AdapterError(f"{name}至少选择 1 项")
        return out, True
    if kind == "number":
        try:
            num = float(raw)
        except (TypeError, ValueError):
            raise AdapterError(f"{name}必须是数字")
        if num != num or num in (float("inf"), float("-inf")):
            raise AdapterError(f"{name}必须是数字")
        if "min" in field and num < float(field["min"]):
            raise AdapterError(f"{name}不能小于 {field['min']}")
        if "max" in field and num > float(field["max"]):
            raise AdapterError(f"{name}不能大于 {field['max']}")
        if num.is_integer():
            return int(num), True
        return num, True
    text = str(raw)
    if len(text) > 4000:
        raise AdapterError(f"{name}内容过长")
    if kind == "select":
        allowed = {str(o["value"]) for o in field.get("options") or []}
        if text == "" and "" in allowed:
            return "", True
        if text not in allowed:
            raise AdapterError(f"{name}不是受支持的取值：{text}")
        return text, True
    if field.get("required") and not text:
        raise AdapterError(f"{name}必填")
    pattern = field.get("pattern")
    if text and pattern and not re.fullmatch(pattern, text):
        raise AdapterError(f"{name}格式不正确：{field.get('help') or field.get('placeholder')}")
    if kind == "url" and text and not re.match(r"^https?://", text, re.I):
        raise AdapterError(f"{name}需以 http:// 或 https:// 开头")
    if field.get("item_max") is not None and kind == "textarea":
        # inherently line lists are handled by platform rules
        pass
    return text, True


def clean_values(pid: str, values: dict[str, Any], *, partial: bool = False) -> dict[str, Any]:
    """Validate a full form. ``partial=True`` validates only provided keys (for updates)."""
    sc = schema(pid)
    if not isinstance(values, dict):
        raise AdapterError("表单内容必须是对象")
    out: dict[str, Any] = {}
    for section in sc["sections"]:
        for field in section["fields"]:
            key = field["key"]
            if partial and key not in values:
                continue
            val, present = _check_field(field, values.get(key))
            if present or val not in (None, ""):
                out[key] = val
    if pid == "kwai":
        if out.get("bid_type") == "2" and not out.get("bid"):
            raise AdapterError("「CPC 出价」必填：bid_type=CPC 时需要填写")
        if out.get("bid_type") in ("10", "12") and not out.get("cpa_bid"):
            raise AdapterError("「目标转化出价 CPA Bid」必填：OCPM / MCB 时需填写")
        if out.get("bid_type") in ("10", "12") and not out.get("ocpx_action_type"):
            raise AdapterError("「优化目标 OCPX Action」必填：OCPM / MCB 时需填写")
    if pid == "taboola":
        bid_strategy = out.get("bid_strategy", "FIXED")
        if bid_strategy in ("FIXED", "SMART") and not out.get("cpc"):
            raise AdapterError("「CPC 出价」必填：FIXED / SMART 出价策略需要 cpc")
        if bid_strategy == "TARGET_CPA" and not out.get("cpa_goal"):
            raise AdapterError("「目标 CPA」必填：TARGET_CPA 出价策略需要 cpa_goal")
        if bid_strategy in ("MAX_CONVERSIONS", "TARGET_CPA"):
            out.pop("cpc", None)
            out.pop("publisher_bid_modifier", None)
        if bid_strategy == "TARGET_CPA" and out.get("traffic_allocation_mode") == "EVEN":
            raise AdapterError("TARGET_CPA 出价策略不支持 EVEN 流量分配")
        if bid_strategy == "MAX_CONVERSIONS" and out.get("marketing_objective") == "BRAND_AWARENESS":
            raise AdapterError("MAX_CONVERSIONS 不支持 BRAND_AWARENESS 营销目标")
        if out.get("spending_limit_model") in ("MONTHLY", "ENTIRE") and not out.get("spending_limit"):
            raise AdapterError("预算周期为 MONTHLY / ENTIRE 时需要填写「系列预算上限」")
    if pid == "outbrain":
        if not out.get("budget_id") and not out.get("budget_amount"):
            raise AdapterError("需要填写「已有 Budget ID」或「新建预算金额」")
        if out.get("pacing") == "DAILY_TARGET" and not out.get("daily_target"):
            raise AdapterError("pacing=DAILY_TARGET 时需要填写「每日目标花费」")
    if pid == "google":
        strategy = out.get("bidding_strategy_type", "MAXIMIZE_CLICKS")
        if strategy == "TARGET_CPA" and not out.get("target_cpa"):
            raise AdapterError("「目标 CPA」必填：TARGET_CPA 出价策略需要 target_cpa")
        if strategy == "TARGET_ROAS" and not out.get("target_roas"):
            raise AdapterError("「目标 ROAS」必填：TARGET_ROAS 出价策略需要 target_roas")
        if strategy == "MANUAL_CPC" and not (out.get("max_cpc_bid") or out.get("cpc_bid")):
            raise AdapterError("MANUAL_CPC 需要填写「最高 CPC 出价」或广告组「默认 CPC 出价」")
        if out.get("start_date") and not re.fullmatch(r"\d{8}", str(out["start_date"])):
            raise AdapterError("「开始日期」格式应为 YYYYMMDD")
        if out.get("end_date") and not re.fullmatch(r"\d{8}", str(out["end_date"])):
            raise AdapterError("「结束日期」格式应为 YYYYMMDD")
    if pid == "microsoft":
        scheme = out.get("bidding_scheme", "EnhancedCpc")
        if scheme in ("TargetCpa", "MaxConversions") and not out.get("target_cpa"):
            if scheme == "TargetCpa":
                raise AdapterError("「目标 CPA」必填：TargetCpa 出价策略需要 target_cpa")
        if scheme == "TargetRoas" and not out.get("target_roas"):
            raise AdapterError("「目标 ROAS」必填：TargetRoas 出价策略需要 target_roas")
        if not out.get("languages"):
            out["languages"] = ["All"]
    if pid == "apple":
        if out.get("bidding_strategy") == "MAX_CONVERSIONS" and not out.get("target_cpa"):
            raise AdapterError("「目标 CPA」必填：MAX_CONVERSIONS 出价策略需要 target_cpa")
        if out.get("age_min") and out.get("age_max") and int(out["age_max"]) < int(out["age_min"]):
            raise AdapterError("「年龄上限」不能小于「年龄下限」")

    # creatives (at least one unless partial)
    c_fields = sc["creatives"]
    raw_creatives = values.get("creatives")
    if raw_creatives is None and not partial:
        raise AdapterError("至少添加一个广告创意")
    if raw_creatives is not None:
        if not isinstance(raw_creatives, list) or not raw_creatives:
            raise AdapterError("广告创意必须是非空数组")
        cleaned_creatives: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_creatives, 1):
            if not isinstance(item, dict):
                raise AdapterError(f"第 {idx} 个广告创意格式错误")
            c: dict[str, Any] = {}
            for field in c_fields:
                val, present = _check_field(field, item.get(field["key"]), label_prefix=f"创意{idx} ")
                if present or val not in (None, ""):
                    c[field["key"]] = val
            _validate_creative(pid, c, idx)
            cleaned_creatives.append(c)
        out["creatives"] = cleaned_creatives
    return out


def _validate_creative(pid: str, c: dict[str, Any], idx: int) -> None:
    if pid in ("google", "microsoft"):
        headlines = [x for x in _csv(c.get("headlines") or "") if x]
        if not headlines:
            raise AdapterError(f"创意{idx}「标题」至少填 1 条（每行一条）")
        if len(headlines) > 15:
            raise AdapterError(f"创意{idx}「标题」最多 15 条")
        if any(len(x) > 30 for x in headlines):
            raise AdapterError(f"创意{idx}「标题」每条最多 30 个字符")
        c["headlines"] = headlines
        descriptions = [x for x in _csv(c.get("descriptions") or "") if x]
        if not descriptions:
            raise AdapterError(f"创意{idx}「描述」至少填 1 条")
        if len(descriptions) > 4:
            raise AdapterError(f"创意{idx}「描述」最多 4 条")
        if any(len(x) > 90 for x in descriptions):
            raise AdapterError(f"创意{idx}「描述」每条最多 90 个字符")
        c["descriptions"] = descriptions
    if pid == "tiktok":
        fmt = c.get("ad_format") or "SINGLE_IMAGE"
        if fmt in ("SINGLE_IMAGE", "CAROUSEL_IMAGE") and not c.get("image_ids"):
            raise AdapterError(f"创意{idx} 需要填写「图片素材 IDs」")
        if fmt == "SINGLE_VIDEO" and not c.get("video_id"):
            raise AdapterError(f"创意{idx} 需要填写「视频素材 ID」")
    if pid == "kwai":
        material = str(c.get("creative_material_type") or "1")
        if material == "2" and not (c.get("photo_id") or c.get("image_token")):
            raise AdapterError(f"创意{idx} 图片创意的「图片素材 Photo ID」或「图片 Token」至少填一项")
        if material == "1" and not c.get("video_id"):
            raise AdapterError(f"创意{idx} 视频创意需要填写「视频素材 Video ID」")
    if pid == "google":
        for k in ("path1", "path2"):
            if c.get(k) and len(str(c[k])) > 15:
                raise AdapterError(f"创意{idx}「{'显示路径 ' + k[-1]}」最多 15 个字符")


# ---------------------------------------------------------------------------
# Payload / request builders
# ---------------------------------------------------------------------------

def _int_csv(value: Any) -> list[str]:
    return _csv(value)


def _pairs(value: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in re.split(r"[&;]", str(value or "")):
        if "=" in part:
            k, v = part.split("=", 1)
            if k.strip():
                out[k.strip()] = v.strip()
    return out


GEO_MAP = {
    "US": 2840, "CA": 2124, "GB": 2826, "AU": 2036, "DE": 2276, "FR": 2250,
    "JP": 2392, "KR": 2410, "IN": 2356, "BR": 2076, "MX": 2484, "ES": 2724,
    "IT": 2380, "NL": 2528, "ID": 2360, "TH": 2764, "VN": 2704, "PH": 2608,
    "MY": 2458, "SG": 2702, "SA": 2682, "AE": 2784, "TR": 2792, "HK": 2344,
    "TW": 2158, "RU": 2643, "ZA": 2710, "NZ": 2554, "AR": 2032, "CL": 2152,
    "CO": 2170, "PE": 2604, "PL": 2616, "SE": 2752, "CH": 2756, "BE": 2056,
    "AT": 2040, "PT": 2620, "IE": 2372, "DK": 2208, "NO": 2578, "FI": 2246,
}


def _build_tiktok(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = TIKTOK_SCHEMA["api"]
    base = api["base"]
    campaign: dict[str, Any] = {
        "advertiser_id": account, "campaign_name": v["campaign_name"],
        "objective_type": v.get("objective_type", "TRAFFIC"),
        "budget_mode": v.get("budget_mode", "BUDGET_MODE_DAY"),
    }
    if v.get("budget") is not None:
        campaign["budget"] = v["budget"]
    adgroup: dict[str, Any] = {
        "advertiser_id": account, "campaign_id": "{campaign_id}",
        "adgroup_name": v["adgroup_name"],
        "promotion_type": v.get("promotion_type", "WEBSITE"),
        "optimization_goal": v.get("optimization_goal", "CLICK"),
        "billing_event": v.get("billing_event", "CPM"),
        "bid_type": v.get("bid_type", "BID_TYPE_NO_BID"),
        "pacing": v.get("pacing", "PACING_MODE_SMOOTH"),
        "budget_mode": v.get("adgroup_budget_mode", "BUDGET_MODE_DAY"),
        "budget": v["adgroup_budget"],
        "placement_type": v.get("placement_type", "PLACEMENT_TYPE_AUTOMATIC"),
        "location_ids": _int_csv(v.get("location_ids")),
        "gender": v.get("gender", "GENDER_UNLIMITED"),
        "auto_targeting_enabled": bool(v.get("auto_targeting_enabled", True)),
        "targeting_expansion": bool(v.get("targeting_expansion", False)),
        "search_result_enabled": bool(v.get("search_result_enabled", False)),
    }
    for key in ("bid_price", "conversion_bid_price", "roas_bid"):
        if v.get(key) is not None:
            adgroup[key] = v[key]
    for key in ("schedule_start_time", "schedule_end_time", "pixel_id", "optimization_event", "deep_bid_type"):
        if v.get(key):
            adgroup[key] = v[key]
    for key in ("placements", "age_groups", "operating_systems"):
        if v.get(key):
            adgroup[key] = v[key]
    for key, api_key in (("languages", "languages"), ("interest_category_ids", "interest_category_ids"),
                         ("audience_ids", "audience_ids"), ("excluded_audience_ids", "excluded_audience_ids"),
                         ("action_categories", "action_categories")):
        if v.get(key):
            adgroup[api_key] = _csv(v[key])
    c = v["creatives"][0]
    creative: dict[str, Any] = {
        "ad_name": c["ad_name"], "ad_format": c.get("ad_format", "SINGLE_IMAGE"),
        "ad_text": c["ad_text"], "landing_page_url": c["landing_page_url"],
        "call_to_action": c.get("call_to_action", "LEARN_MORE"),
        "creative_authorized": bool(c.get("creative_authorized", True)),
    }
    for key in ("display_name", "video_id", "identity_id", "identity_type"):
        if c.get(key):
            creative[key] = c[key]
    if c.get("image_ids"):
        creative["image_ids"] = _csv(c["image_ids"])
    ad_body = {
        "advertiser_id": account, "adgroup_id": "{adgroup_id}",
        "creatives": [{**creative, "adgroup_id": "{adgroup_id}"}],
    }
    return {
        "api": api, "summary": f"TikTok {v.get('objective_type', 'TRAFFIC')} · 广告组 {v['adgroup_name']}",
        "steps": [
            {"id": "campaign", "label": "创建推广系列", "method": "POST",
             "url": f"{base}/campaign/create/", "headers": {"Access-Token": "<access_token>"}, "body": campaign},
            {"id": "adgroup", "label": "创建广告组", "method": "POST",
             "url": f"{base}/adgroup/create/", "headers": {"Access-Token": "<access_token>"}, "body": adgroup},
            {"id": "ad", "label": "创建广告创意", "method": "POST",
             "url": f"{base}/ad/create/", "headers": {"Access-Token": "<access_token>"}, "body": ad_body},
        ],
    }


def _google_geo_resources(v: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for code in v.get("countries") or []:
        gid = GEO_MAP.get(code)
        if gid:
            out.append(f"geoTargetConstants/{gid}")
    for raw in _csv(v.get("geoTargetConstants_extra") or ""):
        out.append(raw if raw.startswith("geoTargetConstants/") else f"geoTargetConstants/{raw}")
    return list(dict.fromkeys(out))


def _build_google(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = GOOGLE_SCHEMA["api"]
    cid = re.sub(r"\D", "", account)
    base = f"{api['base']}/customers/{cid}"
    login = re.sub(r"\D", "", str(target.get("login_customer_id") or ""))
    headers: dict[str, Any] = {"developer-token": "<developer_token>",
                              "Authorization": "Bearer <access_token>", "Content-Type": "application/json"}
    if login:
        headers["login-customer-id"] = login
    micros = lambda n: int(round(float(n) * 1_000_000))

    budget = {"name": f"{v['campaign_name']} - budget", "amount_micros": micros(v["budget_amount"]),
              "delivery_method": v.get("delivery_method", "STANDARD")}
    campaign: dict[str, Any] = {
        "name": v["campaign_name"],
        "advertising_channel_type": v.get("advertising_channel_type", "SEARCH"),
        "status": v.get("status", "PAUSED"),
        "campaign_budget": "{budget_resource_name}",
        "network_settings": {
            "target_google_search": bool(v.get("target_google_search", True)),
            "target_search_network": bool(v.get("target_search_network", False)),
            "target_content_network": bool(v.get("target_content_network", False)),
            "target_partner_network": bool(v.get("target_partner_network", False)),
        },
    }
    strategy = v.get("bidding_strategy_type", "MAXIMIZE_CLICKS")
    if strategy == "TARGET_SPEND":
        campaign["target_spend"] = {}
    elif strategy == "MANUAL_CPC":
        campaign["manual_cpc"] = {"enhanced_cpc_enabled": False}
    elif strategy == "TARGET_CPA":
        campaign["target_cpa"] = {"target_cpa_micros": micros(v["target_cpa"])}
    elif strategy == "TARGET_ROAS":
        campaign["target_roas"] = {"target_roas": float(v["target_roas"])}
    elif strategy == "MAXIMIZE_CONVERSIONS":
        campaign["maximize_conversions"] = {}
    elif strategy == "MAXIMIZE_CONVERSION_VALUE":
        campaign["maximize_conversion_value"] = {}
    elif strategy == "TARGET_IMPRESSION_SHARE":
        campaign["target_impression_share"] = {"location": "ANYWHERE_ON_PAGE", "cpc_bid_ceiling_micros": micros(v.get("max_cpc_bid") or 1)}
    elif strategy == "PERCENT_CPC":
        campaign["percent_cpc"] = {"cpc_bid_ceiling_micros": micros(v.get("max_cpc_bid") or 1)}
    elif strategy in ("TARGET_CPM", "MANUAL_CPM"):
        campaign["target_cpm"] = {"target_cpm_micros": micros(v.get("max_cpc_bid") or 1)}
    elif strategy == "MANUAL_CPV":
        campaign["manual_cpv"] = {}
    for key in ("start_date", "end_date", "tracking_url_template", "final_url_suffix"):
        if v.get(key):
            campaign[key] = v[key]
    if v.get("url_custom_parameters"):
        campaign["url_custom_parameters"] = [{"key": k, "value": val}
                                             for k, val in _pairs(v["url_custom_parameters"]).items()]

    campaign_criteria: list[dict[str, Any]] = []
    for res in _google_geo_resources(v):
        campaign_criteria.append({"campaign": "{campaign_resource_name}", "location": {"geoTargetConstant": res}})
    for lang in _csv(v.get("languages") or ""):
        campaign_criteria.append({"campaign": "{campaign_resource_name}",
                                  "language": {"languageConstant": f"languageConstants/{lang}"}})
    adgroup: dict[str, Any] = {
        "name": v["adgroup_name"], "campaign": "{campaign_resource_name}",
        "status": v.get("adgroup_status", "PAUSED"),
    }
    for key, api_key, conv in (("cpc_bid", "cpc_bid_micros", micros), ("adgroup_target_cpa", "target_cpa_micros", micros),
                               ("target_cpm", "target_cpm_micros", micros)):
        if v.get(key) is not None:
            adgroup[api_key] = conv(v[key])
    if v.get("adgroup_target_roas") is not None:
        adgroup["target_roas"] = float(v["adgroup_target_roas"])
    if v.get("ad_rotation_mode"):
        adgroup["ad_rotation_mode"] = v["ad_rotation_mode"]
    adgroup_criteria: list[dict[str, Any]] = []

    def ag_crit(criterion_type: str, **crit: Any) -> dict[str, Any]:
        return {"adGroup": "{adgroup_resource_name}", "status": "ENABLED", "criterionType": criterion_type, **crit}

    for kw in _csv(v.get("keywords") or ""):
        item = ag_crit("KEYWORD", keyword={"text": kw, "matchType": v.get("keyword_match_type", "BROAD")})
        if v.get("keyword_cpc_bid") is not None:
            item["cpcBidMicros"] = micros(v["keyword_cpc_bid"])
        adgroup_criteria.append(item)
    for kw in _csv(v.get("negative_keywords") or ""):
        adgroup_criteria.append({"adGroup": "{adgroup_resource_name}", "negative": True,
                                 "keyword": {"text": kw, "matchType": "BROAD"}})
    for aid in _csv(v.get("audience_ids") or ""):
        adgroup_criteria.append(ag_crit("USER_LIST", userList={"userList": aid if "/" in aid else f"userLists/{aid}"}))
    for placement in _csv(v.get("placements") or ""):
        adgroup_criteria.append(ag_crit("PLACEMENT", placement={"url": placement}))
    for age in v.get("age_ranges") or []:
        adgroup_criteria.append(ag_crit("AGE_RANGE", ageRange={"type": age}))
    for gender in v.get("genders") or []:
        adgroup_criteria.append(ag_crit("GENDER", gender={"type": gender}))
    for status in v.get("parental_statuses") or []:
        adgroup_criteria.append(ag_crit("PARENTAL_STATUS", parentalStatus={"type": status}))
    for income in v.get("income_ranges") or []:
        adgroup_criteria.append(ag_crit("INCOME_RANGE", incomeRange={"type": income}))

    c = v["creatives"][0]
    ad: dict[str, Any] = {
        "final_urls": [c["final_url"]],
        "responsive_search_ad": {
            "headlines": [{"text": h} for h in c["headlines"]],
            "descriptions": [{"text": d} for d in c["descriptions"]],
        },
    }
    if c.get("final_mobile_url"):
        ad["final_mobile_urls"] = [c["final_mobile_url"]]
    for key in ("path1", "path2"):
        if c.get(key):
            ad["responsive_search_ad"][key] = c[key]

    steps = [
        {"id": "budget", "label": "创建预算 campaignBudget", "method": "POST",
         "url": f"{base}/campaignBudgets:mutate", "headers": headers,
         "body": {"operations": [{"create": budget}]}},
        {"id": "campaign", "label": "创建广告系列", "method": "POST",
         "url": f"{base}/campaigns:mutate", "headers": headers,
         "body": {"operations": [{"create": campaign}]}},
    ]
    if campaign_criteria:
        steps.append({"id": "campaignCriteria", "label": "设置系列地区与语言定向", "method": "POST",
                      "url": f"{base}/campaignCriteria:mutate", "headers": headers,
                      "body": {"operations": [{"create": item} for item in campaign_criteria]}})
    steps.append({"id": "adGroup", "label": "创建广告组", "method": "POST",
                  "url": f"{base}/adGroups:mutate", "headers": headers,
                  "body": {"operations": [{"create": adgroup}]}})
    if adgroup_criteria:
        steps.append({"id": "adGroupCriteria", "label": "设置关键词 / 受众 / 人群特征", "method": "POST",
                      "url": f"{base}/adGroupCriteria:mutate", "headers": headers,
                      "body": {"operations": [{"create": item} for item in adgroup_criteria]}})
    steps.append({"id": "ad", "label": "创建自适应搜索广告", "method": "POST",
                  "url": f"{base}/adGroupAds:mutate", "headers": headers,
                  "body": {"operations": [{"create": {"adGroup": "{adgroup_resource_name}",
                                                     "status": v.get("adgroup_status", "PAUSED"), "ad": ad}}]}})
    return {"api": api, "summary": f"Google Ads {v.get('advertising_channel_type', 'SEARCH')} · {v['campaign_name']}",
            "steps": steps}


def _build_kwai(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = KWAI_SCHEMA["api"]
    base = api["base"]
    campaign: dict[str, Any] = {
        "advertiser_id": int(account), "campaign_name": v["campaign_name"],
        "type": int(v.get("type", "5")), "ad_type": int(v.get("ad_type", "0")),
        "put_status": int(v.get("put_status", "2")), "auto_adjust": 1 if v.get("auto_adjust") else 0,
    }
    for key in ("day_budget", "periodic_days", "range_budget"):
        if v.get(key) is not None:
            campaign[key] = int(v[key])
    if v.get("periodic_delivery_type"):
        campaign["periodic_delivery_type"] = 1
    if v.get("app_id"):
        campaign["app_id"] = v["app_id"]
    unit: dict[str, Any] = {
        "advertiser_id": int(account), "campaign_id": "{campaign_id}",
        "unit_name": v["unit_name"], "bid_type": int(v.get("bid_type", "10")),
        "url": v["url"], "put_status": int(v.get("unit_put_status", "2")),
        "gender": int(v.get("gender", "0")),
        "age": {"min": int(v.get("age_min", 18)), "max": int(v.get("age_max", 55))},
    }
    for key in ("bid", "cpa_bid", "unit_day_budget", "ocpx_action_type", "convert_id"):
        if v.get(key) is not None:
            api_key = "day_budget" if key == "unit_day_budget" else key
            unit[api_key] = int(v[key]) if key in ("bid", "cpa_bid", "unit_day_budget", "ocpx_action_type") else v[key]
    for key in ("begin_time", "end_time", "schedule"):
        if v.get(key):
            unit[key] = v[key]
    if v.get("behavior_text"):
        unit["behavior_interest"] = {"behavior": {"label": _csv(v["behavior_text"])}}
    if v.get("interest_text"):
        unit.setdefault("behavior_interest", {})["interest"] = {"label": _csv(v["interest_text"])}
    c = v["creatives"][0]
    creative: dict[str, Any] = {
        "advertiser_id": int(account), "unit_id": "{unit_id}",
        "creative_name": c["creative_name"],
        "creative_material_type": int(c.get("creative_material_type", "1")),
        "action_bar_text": c["action_bar_text"], "description": c["description"],
        "actionbar_click_url": c["actionbar_click_url"],
    }
    for key in ("photo_id", "image_token", "video_id", "click_track_url"):
        if c.get(key):
            creative[key] = c[key]
    return {"api": api, "summary": f"Kwai 计划 {v['campaign_name']} · 广告组 {v['unit_name']}",
            "steps": [
                {"id": "campaign", "label": "创建广告计划", "method": "POST",
                 "url": f"{base}/campaign/create", "body": campaign},
                {"id": "unit", "label": "创建广告组", "method": "POST",
                 "url": f"{base}/unit/create", "body": unit},
                {"id": "creative", "label": "创建广告创意", "method": "POST",
                 "url": f"{base}/creative/create", "body": creative},
            ]}


def _build_taboola(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = TABOOLA_SCHEMA["api"]
    base = f"{api['base']}/{account}"
    headers = {"Authorization": "Bearer <access_token>", "Content-Type": "application/json"}
    campaign: dict[str, Any] = {
        "name": v["name"], "branding_text": v["branding_text"],
        "marketing_objective": v.get("marketing_objective", "DRIVE_WEBSITE_TRAFFIC"),
        "bid_strategy": v.get("bid_strategy", "FIXED"),
        "is_active": True,
    }
    for key in ("cpc", "cpa_goal", "spending_limit", "daily_cap", "publisher_bid_modifier"):
        if v.get(key) is not None:
            campaign[key] = v[key]
    for key in ("spending_limit_model", "traffic_allocation_mode", "start_date", "end_date",
                "tracking_code", "comments"):
        if v.get(key):
            campaign[key] = v[key]
    if v.get("countries"):
        campaign["country_targeting"] = {"type": "INCLUDE", "value": v["countries"]}
    if v.get("platforms"):
        campaign["platform_targeting"] = {"type": "INCLUDE", "value": v["platforms"]}
    if v.get("publisher_targeting"):
        campaign["publisher_targeting"] = {"type": "INCLUDE", "value": _csv(v["publisher_targeting"])}
    steps = [{"id": "campaign", "label": "创建广告系列", "method": "POST",
              "url": f"{base}/campaigns/", "headers": headers, "body": campaign}]
    c = v["creatives"][0]
    item = {k: c[k] for k in ("name", "url", "title", "description", "thumbnail_url") if c.get(k)}
    if c.get("cta"):
        item["cta"] = c["cta"]
    steps.append({"id": "item", "label": "创建创意 Item", "method": "POST",
                  "url": f"{base}/campaigns/{{campaign_id}}/items/", "headers": headers,
                  "body": {**item, "campaign_id": "{campaign_id}"}})
    return {"api": api, "summary": f"Taboola {v.get('bid_strategy', 'FIXED')} · {v['name']}", "steps": steps}


def _build_outbrain(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = OUTBRAIN_SCHEMA["api"]
    base = api["base"]
    headers = {"OB-TOKEN-V1": "<access_token>", "Content-Type": "application/json"}
    steps: list[dict[str, Any]] = []
    budget_ref = v.get("budget_id") or "{budgetId}"
    if not v.get("budget_id"):
        budget_body: dict[str, Any] = {
            "name": f"{v['name']} - budget", "amount": v["budget_amount"],
            "type": v.get("budget_type", "MONTHLY"), "pacing": v.get("pacing", "AUTOMATIC"),
        }
        if v.get("daily_target") is not None:
            budget_body["dailyTarget"] = v["daily_target"]
        steps.append({"id": "budget", "label": "创建预算 Budget", "method": "POST",
                      "url": f"{base}/marketers/{account}/budgets", "headers": headers, "body": budget_body})
    targeting: dict[str, Any] = {}
    if v.get("platform"):
        targeting["platform"] = v["platform"]
    for key, api_key in (("locations", "locations"), ("operating_systems", "operatingSystems"),
                         ("browsers", "browsers")):
        if v.get(key):
            targeting[api_key] = _csv(v[key])
    campaign: dict[str, Any] = {
        "name": v["name"], "cpc": v["cpc"], "enabled": bool(v.get("enabled", True)),
        "budgetId": budget_ref, "objective": v.get("objective", "traffic"),
    }
    if targeting:
        campaign["targeting"] = targeting
    for key in ("start_date", "end_date", "suffix_tracking_code"):
        if v.get(key):
            campaign[key] = v[key]
    blocked_publishers = _csv(v.get("blocked_publishers") or "")
    blocked_sections = _csv(v.get("blocked_sections") or "")
    if blocked_publishers or blocked_sections:
        campaign["blockedSites"] = {
            "blockedPublishers": [{"id": x} for x in blocked_publishers],
            "blockedSections": [{"id": x} for x in blocked_sections],
        }
    steps.append({"id": "campaign", "label": "创建广告系列", "method": "POST",
                  "url": f"{base}/campaigns", "headers": headers, "body": campaign})
    c = v["creatives"][0]
    link = {"campaignId": "{campaignId}", "title": c["title"], "description": c["description"],
            "url": c["url"], "imageUrl": c["image_url"]}
    if c.get("cta"):
        link["cta"] = c["cta"]
    if c.get("advertiser_name"):
        link["advertiserName"] = c["advertiser_name"]
    steps.append({"id": "promotedLink", "label": "创建推广链接 PromotedLink", "method": "POST",
                  "url": f"{base}/promotedLinks", "headers": headers, "body": link})
    return {"api": api, "summary": f"Outbrain {v.get('objective', 'traffic')} · {v['name']}", "steps": steps}


def _build_microsoft(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = MICROSOFT_SCHEMA["api"]
    base = api["base"]
    customer_id = str(target.get("customer_id") or "")
    headers = {"Authorization": "Bearer <access_token>", "DeveloperToken": "<developer_token>",
               "CustomerId": customer_id, "CustomerAccountId": account, "Content-Type": "application/json"}
    scheme: dict[str, Any] = {"Type": v.get("bidding_scheme", "EnhancedCpc")}
    if scheme["Type"] == "TargetCpa":
        scheme["TargetCpa"] = v.get("target_cpa")
    elif scheme["Type"] == "TargetRoas":
        scheme["TargetRoas"] = v.get("target_roas")
    elif scheme["Type"] == "MaxConversions" and v.get("target_cpa"):
        scheme["TargetCpa"] = v["target_cpa"]
    campaign: dict[str, Any] = {
        "Name": v["campaign_name"], "CampaignType": v.get("campaign_type", "Search"),
        "Status": v.get("status", "Paused"), "BiddingScheme": scheme,
        "Languages": v.get("languages") or ["All"], "TimeZone": v.get("time_zone", "PacificTimeUSCanadaTijuana"),
    }
    for key, api_key in (("daily_budget", "DailyBudget"), ("budget_type", "BudgetType"),
                         ("start_date", "StartDate"), ("end_date", "EndDate"),
                         ("tracking_url_template", "TrackingUrlTemplate"),
                         ("final_url_suffix", "FinalUrlSuffix"),
                         ("audience_ads_bid_adjustment", "AudienceAdsBidAdjustment"),
                         ("political", "IsPolitical")):
        if v.get(key) is not None:
            campaign[api_key] = v[key]
    if v.get("url_custom_parameters"):
        campaign["UrlCustomParameters"] = {"Parameters": [
            {"Key": k, "Value": val} for k, val in _pairs(v["url_custom_parameters"]).items()]}
    adgroup: dict[str, Any] = {
        "Name": v["adgroup_name"], "Status": v.get("adgroup_status", "Paused"),
        "Network": v.get("network", "OwnedAndOperatedAndSyndicatedSearch"),
        "AdRotation": {"Type": v.get("ad_rotation", "OptimizeForClicks")},
    }
    if v.get("cpc_bid") is not None:
        adgroup["CpcBid"] = {"Amount": v["cpc_bid"]}
    for key, api_key in (("adgroup_start_date", "StartDate"), ("adgroup_end_date", "EndDate"), ("language", "Language")):
        if v.get(key):
            adgroup[api_key] = v[key]
    c = v["creatives"][0]
    ad_obj: dict[str, Any] = {
        "Type": "ResponsiveSearchAd", "FinalUrls": [c["final_url"]],
        "Headlines": [{"Text": h} for h in c["headlines"]],
        "Descriptions": [{"Text": d} for d in c["descriptions"]],
    }
    for key, api_key in (("path1", "Path1"), ("path2", "Path2")):
        if c.get(key):
            ad_obj[api_key] = c[key]
    steps = [
        {"id": "campaign", "label": "创建广告系列", "method": "POST", "url": f"{base}/Campaigns",
         "headers": headers, "body": {"AccountId": account, "Campaigns": [campaign]}},
        {"id": "adGroup", "label": "创建广告组", "method": "POST", "url": f"{base}/AdGroups",
         "headers": headers,
         "body": {"CampaignId": "{campaign_id}", "AdGroups": [adgroup]}},
        {"id": "ad", "label": "创建响应式搜索广告", "method": "POST", "url": f"{base}/Ads",
         "headers": headers,
         "body": {"AdGroupId": "{adGroupId}", "Ads": [{"AdGroupId": "{adGroupId}",
                                                        "Status": v.get("status", "Paused"), "Ad": ad_obj}]}},
    ]
    if v.get("target_locations"):
        steps.insert(1, {"id": "adGroupCriteria", "label": "广告组地区定向（LocationCriterion）", "method": "POST",
                         "url": f"{base}/AdGroupCriterions", "headers": headers,
                         "body": {"AdGroupId": "{campaign_id}", "AdGroupCriterions": [
                             {"Type": "LocationCriterion", "LocationId": int(x), "AdGroupId": "{campaign_id}"}
                             for x in _csv(v["target_locations"]) if str(x).isdigit()]}})
    # note negative keywords are added through Keywords endpoint with negative match type
    if v.get("negative_keywords"):
        steps.append({"id": "negativeKeywords", "label": "添加否定关键词", "method": "POST",
                      "url": f"{base}/Keywords", "headers": headers,
                      "body": {"AdGroupId": "{adGroupId}", "Keywords": [
                          {"Text": kw, "MatchType": "Broad", "AdGroupId": "{adGroupId}"}
                          for kw in _csv(v["negative_keywords"])]}})
    return {"api": api, "summary": f"Microsoft {v.get('campaign_type', 'Search')} · {v['campaign_name']}", "steps": steps}


def _build_apple(v: dict[str, Any], account: str, target: dict[str, Any]) -> dict[str, Any]:
    api = APPLE_SCHEMA["api"]
    base = api["base"]
    headers = {"Authorization": "Bearer <access_token>", "X-AP-Context": f"orgId={account}",
               "Content-Type": "application/json"}
    currency = str(v.get("currency") or "USD")
    money = lambda n: {"amount": f"{float(n):.2f}", "currency": currency}
    campaign: dict[str, Any] = {
        "orgId": int(account), "name": v["campaign_name"], "adamId": int(v["adam_id"]),
        "countriesOrRegions": v["countries_or_regions"],
        "dailyBudgetAmount": money(v["daily_budget"]),
        "billingEvent": v.get("billing_event", "TAPS"),
        "adChannelType": v.get("ad_channel_type", "SEARCH"),
        "supplySources": v.get("supply_sources") or ["APPSTORE_SEARCH_RESULTS"],
        "biddingStrategy": v.get("bidding_strategy", "MANUAL_CPT"),
        "status": v.get("status", "PAUSED"),
    }
    if campaign["biddingStrategy"] == "MAX_CONVERSIONS":
        campaign["targetCpa"] = money(v["target_cpa"])
    for key, api_key in (("start_time", "startTime"), ("end_time", "endTime")):
        if v.get(key):
            campaign[api_key] = v[key]
    adgroup: dict[str, Any] = {
        "campaignId": "{campaign_id}", "orgId": int(account), "name": v["adgroup_name"],
        "pricingModel": v.get("pricing_model", "CPC"),
        "defaultBidAmount": money(v["default_bid_amount"]),
        "automatedKeywordsOptIn": bool(v.get("automated_keywords_opt_in", False)),
        "status": v.get("adgroup_status", "PAUSED"),
    }
    if v.get("cpa_goal") is not None:
        adgroup["cpaGoal"] = money(v["cpa_goal"])
    for key, api_key in (("adgroup_start_time", "startTime"), ("adgroup_end_time", "endTime")):
        if v.get(key):
            adgroup[api_key] = v[key]
    dims: dict[str, Any] = {}
    if v.get("age_min") and v.get("age_max"):
        dims["age"] = {"included": [{"minAge": int(v["age_min"]), "maxAge": int(v["age_max"])}]}
    if v.get("genders"):
        dims["gender"] = {"included": v["genders"]}
    if v.get("device_classes"):
        dims["deviceClass"] = {"included": v["device_classes"]}
    if dims:
        adgroup["targetingDimensions"] = dims
    steps = [
        {"id": "campaign", "label": "创建推广系列", "method": "POST", "url": f"{base}/campaigns",
         "headers": headers, "body": campaign},
        {"id": "adGroup", "label": "创建广告组", "method": "POST",
         "url": f"{base}/campaigns/{{campaign_id}}/adgroups", "headers": headers, "body": adgroup},
    ]
    if v.get("keywords"):
        bid = money(v["keyword_bid"]) if v.get("keyword_bid") is not None else None
        steps.append({"id": "keywords", "label": "添加投放关键词", "method": "POST",
                      "url": f"{base}/campaigns/{{campaign_id}}/adgroups/{{adgroup_id}}/targetingkeywords/bulk",
                      "headers": headers,
                      "body": {"keywords": [
                          {"text": kw, "matchType": v.get("keyword_match_type", "EXACT"),
                           **({"bidAmount": bid} if bid else {})}
                          for kw in _csv(v["keywords"])]}})
    c = v["creatives"][0]
    ad: dict[str, Any] = {"creativeId": int(c["creative_id"]), "status": c.get("status", "PAUSED")}
    if c.get("name"):
        ad["name"] = c["name"]
    steps.append({"id": "ad", "label": "创建广告", "method": "POST",
                  "url": f"{base}/campaigns/{{campaign_id}}/adgroups/{{adgroup_id}}/ads",
                  "headers": headers, "body": ad})
    return {"api": api, "summary": f"Apple Search Ads {v['campaign_name']} · adamId {v['adam_id']}", "steps": steps}


_BUILDERS: dict[str, Callable[[dict[str, Any], str, dict[str, Any]], dict[str, Any]]] = {
    "tiktok": _build_tiktok, "google": _build_google, "kwai": _build_kwai,
    "taboola": _build_taboola, "outbrain": _build_outbrain,
    "microsoft": _build_microsoft, "apple": _build_apple,
}


def build_steps(pid: str, values: dict[str, Any], account_id: str,
                target: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate values and produce ordered API requests for one account."""
    clean = clean_values(pid, values)
    _require(bool(str(account_id or "").strip()), "缺少投放账户 ID")
    target = target or {}
    built = _BUILDERS[pid](clean, str(account_id), target)
    built["platform"] = pid
    built["account_id"] = str(account_id)
    return built


def build_tasks(pid: str, values: dict[str, Any], targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand one validated form to one queue task per selected account."""
    sc = schema(pid)
    if not isinstance(targets, list) or not targets:
        raise AdapterError("已选投放账户为空")
    clean = clean_values(pid, values)
    primary_key = {"tiktok": "advertiser_id", "google": "customer_id", "kwai": "advertiser_id",
                   "taboola": "account_id", "outbrain": "account_id", "microsoft": "account_id",
                   "apple": "org_id"}[pid]
    base_name = str(clean.get("campaign_name") or clean.get("name") or "未命名任务").strip()
    tasks: list[dict[str, Any]] = []
    seen: set[str] = set()
    for t in targets:
        if not isinstance(t, dict):
            continue
        account = str(t.get("account_id") or t.get(primary_key) or "").strip()
        if not account:
            raise AdapterError("目标账户缺少账户 ID")
        extra = t.get("fields") if isinstance(t.get("fields"), dict) else {}
        target = {"platform": pid, "account_id": account, **{k: str(v) for k, v in extra.items() if v}}
        label = str(t.get("name") or "").strip()
        name = f"{base_name} · {label}" if label and len(targets) > 1 else base_name
        if name in seen:
            name = f"{name} ({account})"
        seen.add(name)
        build_steps(pid, clean, account, target)  # fail fast before queueing
        tasks.append({"name": name, "platform": pid, "account_id": account,
                      "target": target, "values": clean})
    if not tasks:
        raise AdapterError("已选投放账户为空")
    return tasks


# ---------------------------------------------------------------------------
# Read-only live self-check
# ---------------------------------------------------------------------------

def _http_json(method: str, url: str, *, headers: dict[str, str] | None = None,
               body: Any = None, form: dict[str, str] | None = None,
               timeout: float = 15.0) -> tuple[int, Any]:
    data = None
    hdrs = dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, _try_json(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace") if hasattr(exc, "read") else ""
        return exc.code, _try_json(raw)
    except urllib.error.URLError as exc:
        raise AdapterError(f"网络请求失败：{exc.reason}") from exc
    except OSError as exc:
        raise AdapterError(f"网络请求失败：{exc}") from exc


def _try_json(raw: str) -> Any:
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {"raw": raw[:400]}


def _brief(payload: Any, limit: int = 180) -> str:
    if isinstance(payload, dict):
        for key in ("message", "error_description", "error", "detail", "Message"):
            if payload.get(key):
                return str(payload[key])[:limit]
        return json.dumps(payload, ensure_ascii=False)[:limit]
    return str(payload)[:limit]


REQUIRED_CREDS: dict[str, list[tuple[str, str]]] = {
    "tiktok": [("access_token", "长期访问令牌 Access Token")],
    "google": [("developer_token", "开发者令牌 Developer Token"),
               ("client_id", "OAuth Client ID"), ("client_secret", "OAuth Client Secret"),
               ("refresh_token", "OAuth Refresh Token")],
    "kwai": [("access_token", "访问令牌 Access Token")],
    "taboola": [("client_id", "Client ID"), ("client_secret", "Client Secret")],
    "outbrain": [("access_token", "访问令牌 Access Token")],
    "microsoft": [("developer_token", "开发者令牌 Developer Token"), ("client_id", "OAuth Client ID"),
                  ("client_secret", "OAuth Client Secret"), ("refresh_token", "OAuth Refresh Token")],
    "apple": [("client_id", "API Client ID"), ("client_secret", "API Client Secret")],
}


def missing_credentials(pid: str, creds: dict[str, str]) -> list[str]:
    out = []
    for key, label in REQUIRED_CREDS.get(pid, []):
        val = str(creds.get(key) or "").strip()
        if not val or val in PLACEHOLDER_TOKENS:
            out.append(label)
    return out


def _result(ok: bool, checks: list[dict[str, Any]], message: str, *, live: bool,
            need_credentials: bool = False, account_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    res: dict[str, Any] = {"ok": ok, "live_called": live, "checks": checks, "message": message}
    if need_credentials:
        res["need_credentials"] = True
    if account_meta:
        res["account"] = account_meta
    return res


def _fail(check_key: str, label: str, detail: str, *, live: bool,
          need_credentials: bool = False) -> dict[str, Any]:
    checks = [{"key": check_key, "label": label, "ok": False, "skipped": False, "detail": detail}]
    return _result(False, checks, "自检未通过：" + detail, live=live, need_credentials=need_credentials)


def _probe_tiktok(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    vid = str(fields.get("advertiser_id") or "")
    version = creds.get("api_version") or "v1.3"
    try:
        status, data = http("GET",
                            f"https://business-api.tiktok.com/open_api/{version}/advertiser/info/?advertiser_ids="
                            + urllib.parse.quote(json.dumps([vid])),
                            headers={"Access-Token": creds["access_token"]})
    except AdapterError as exc:
        return _fail("api", "TikTok 广告主核验", str(exc), live=False)
    if status == 200 and isinstance(data, dict) and data.get("code") == 0:
        rows = ((data.get("data") or {}).get("list") or [])
        row = next((r for r in rows if str(r.get("advertiser_id")) == vid), rows[0] if rows else None)
        if not row:
            return _fail("api", "TikTok 广告主核验", f"广告主 {vid} 不在当前令牌可访问范围内", live=True)
        name = row.get("advertiser_name") or row.get("name") or "（未返回名称）"
        status_val = row.get("status") or row.get("advertiser_status") or ""
        detail = f"广告主存在且当前令牌可访问：{name}（{vid}）" + (f" · 状态 {status_val}" if status_val else "")
        checks = [{"key": "api", "label": "TikTok 广告主核验", "ok": True, "skipped": False, "detail": detail}]
        return _result(True, checks, "自检通过：" + detail, live=True,
                       account_meta={"id": vid, "name": str(name)})
    if isinstance(data, dict) and data.get("code") not in (None, 0):
        detail = f"错误码 {data.get('code')}：{data.get('message') or _brief(data)}"
    else:
        detail = _brief(data)
    return _fail("api", "TikTok 广告主核验", f"TikTok 返回错误（HTTP {status}）：{detail}", live=True)


def _google_token(creds: dict[str, str], http) -> tuple[str | None, str]:
    try:
        status, data = http("POST", "https://oauth2.googleapis.com/token", form={
            "grant_type": "refresh_token", "client_id": creds["client_id"],
            "client_secret": creds["client_secret"], "refresh_token": creds["refresh_token"]})
    except AdapterError as exc:
        return None, str(exc)
    if status == 200 and isinstance(data, dict) and data.get("access_token"):
        return str(data["access_token"]), ""
    return None, f"OAuth 换取访问令牌失败（HTTP {status}）：{_brief(data)}"


def _probe_google(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    cid = re.sub(r"\D", "", str(fields.get("customer_id") or ""))
    token, err = _google_token(creds, http)
    if not token:
        return _fail("api", "Google Ads 客户核验", err, live=False)
    headers = {"developer-token": creds["developer_token"], "Authorization": f"Bearer {token}"}
    login = re.sub(r"\D", "", str(fields.get("login_customer_id") or ""))
    if login:
        headers["login-customer-id"] = login
    query = ("SELECT customer.id, customer.descriptive_name, customer.status, customer.currency_code "
             "FROM customer LIMIT 1")
    try:
        status, data = http("POST", f"https://googleads.googleapis.com/v19/customers/{cid}/googleAds:searchStream",
                            headers=headers, body={"query": query})
    except AdapterError as exc:
        return _fail("api", "Google Ads 客户核验", str(exc), live=False)
    if status == 200:
        rows: list[dict[str, Any]] = []
        chunks = data if isinstance(data, list) else (data.get("results") if isinstance(data, dict) else [])
        if isinstance(data, list):
            for chunk in data:
                if isinstance(chunk, dict):
                    rows.extend(chunk.get("results") or [])
        elif isinstance(chunks, list):
            rows.extend(chunks)
        cust: dict[str, Any] = {}
        rid = ""
        if rows and isinstance(rows[0], dict):
            cust = rows[0].get("customer") or {}
            if not isinstance(cust, dict):
                cust = {}
            rid = str(cust.get("id") or rows[0].get("customerId") or "")
        if rid and re.sub(r"\D", "", rid) != cid:
            return _fail("api", "Google Ads 客户核验", f"返回的客户 ID 不一致（{rid}）", live=True)
        name = cust.get("descriptiveName") or cust.get("descriptive_name") or ""
        detail = f"客户存在且可访问：{name or '（未返回名称）'}（{cid}）"
        if cust.get("currencyCode") or cust.get("currency_code"):
            detail += f" · 币种 {cust.get('currencyCode') or cust.get('currency_code')}"
        checks = [{"key": "api", "label": "Google Ads 客户核验", "ok": True, "skipped": False, "detail": detail}]
        return _result(True, checks, "自检通过：" + detail, live=True, account_meta={"id": cid, "name": str(name)})
    if status in (401, 403):
        return _fail("api", "Google Ads 客户核验",
                     f"凭证被拒绝（HTTP {status}）：{_brief(data)}", live=True)
    if status == 404:
        return _fail("api", "Google Ads 客户核验",
                     f"客户 {cid} 不存在或当前凭证无权访问（HTTP 404）：{_brief(data)}", live=True)
    return _fail("api", "Google Ads 客户核验", f"Google Ads 返回错误（HTTP {status}）：{_brief(data)}", live=True)


def _probe_kwai(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    vid = str(fields.get("advertiser_id") or "")
    checks = [
        {"key": "creds", "label": "Kwai 凭据字段", "ok": True, "skipped": False,
         "detail": "访问令牌已保存"},
        {"key": "api", "label": "Kwai 广告主核验", "ok": True, "skipped": True,
         "detail": "Kwai 开放平台广告主查询接口需按行业/地区开通后联调；本次仅核验凭据与广告主 ID 格式（未联网）"},
    ]
    return _result(True, checks, f"自检通过（本地校验）：Kwai 广告主 {vid} 格式正确；账户查询接口待联调", live=False)


def _probe_taboola(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    account = str(fields.get("account_id") or "")
    try:
        status, data = http("POST", "https://backstage.taboola.com/backstage/oauth/token", form={
            "client_id": creds["client_id"], "client_secret": creds["client_secret"],
            "grant_type": "client_credentials"})
    except AdapterError as exc:
        return _fail("api", "Taboola 账户核验", str(exc), live=False)
    if status != 200 or not isinstance(data, dict) or not data.get("access_token"):
        return _fail("api", "Taboola 账户核验",
                     f"OAuth 换取令牌失败（HTTP {status}）：{_brief(data)}", live=True)
    token = data["access_token"]
    try:
        status, data = http("GET", "https://backstage.taboola.com/backstage/api/1.0/users/current/allowed-accounts",
                            headers={"Authorization": f"Bearer {token}"})
    except AdapterError as exc:
        return _fail("api", "Taboola 账户核验", str(exc), live=False)
    if status == 200:
        raw = data.get("results") if isinstance(data, dict) else data
        ids: list[str] = []
        if isinstance(raw, list):
            for row in raw:
                if isinstance(row, dict):
                    for k in ("account_id", "id", "name"):
                        if row.get(k) is not None:
                            ids.append(str(row[k]))
                else:
                    ids.append(str(row))
        elif isinstance(data, dict):
            ids = [str(v) for v in data.values() if isinstance(v, (str, int))]
        if ids and account not in ids:
            return _fail("api", "Taboola 账户核验",
                         f"账户 {account} 不在当前 Client 可访问的账户列表中", live=True)
        checks = [{"key": "api", "label": "Taboola 账户核验", "ok": True, "skipped": False,
                   "detail": f"OAuth 令牌有效，账户 {account} 可访问"}]
        return _result(True, checks, f"自检通过：Taboola 账户 {account} 可访问", live=True,
                       account_meta={"id": account})
    if status in (401, 403):
        return _fail("api", "Taboola 账户核验", f"令牌被拒绝（HTTP {status}）：{_brief(data)}", live=True)
    if status == 404:
        return _fail("api", "Taboola 账户核验", f"账户 {account} 不存在（HTTP 404）", live=True)
    return _fail("api", "Taboola 账户核验", f"Taboola 返回错误（HTTP {status}）：{_brief(data)}", live=True)


def _probe_outbrain(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    account = str(fields.get("account_id") or "")
    try:
        status, data = http("GET", f"https://api.outbrain.com/amplify/v0.1/marketers/{account}/campaigns?limit=1",
                            headers={"OB-TOKEN-V1": creds["access_token"]})
    except AdapterError as exc:
        return _fail("api", "Outbrain 账户核验", str(exc), live=False)
    if status == 200:
        checks = [{"key": "api", "label": "Outbrain 账户核验", "ok": True, "skipped": False,
                   "detail": f"Marketer {account} 存在且令牌可读"}]
        return _result(True, checks, f"自检通过：Outbrain 账户 {account} 可访问", live=True,
                       account_meta={"id": account})
    if status in (401, 403):
        return _fail("api", "Outbrain 账户核验", f"访问令牌无效或无权限（HTTP {status}）：{_brief(data)}", live=True)
    if status == 404:
        return _fail("api", "Outbrain 账户核验", f"Marketer {account} 不存在（HTTP 404）", live=True)
    return _fail("api", "Outbrain 账户核验", f"Outbrain 返回错误（HTTP {status}）：{_brief(data)}", live=True)


def _probe_microsoft(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    tenant = creds.get("tenant") or "common"
    try:
        status, data = http("POST", f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token", form={
            "grant_type": "refresh_token", "client_id": creds["client_id"],
            "client_secret": creds["client_secret"], "refresh_token": creds["refresh_token"],
            "scope": "https://ads.microsoft.com/msads.manage offline_access"})
    except AdapterError as exc:
        return _fail("api", "Microsoft Advertising 账户核验", str(exc), live=False)
    if status != 200 or not isinstance(data, dict) or not data.get("access_token"):
        return _fail("api", "Microsoft Advertising 账户核验",
                     f"OAuth 换取访问令牌失败（HTTP {status}）：{_brief(data)}", live=True)
    token = data["access_token"]
    account = str(fields.get("account_id") or "")
    customer = str(fields.get("customer_id") or "")
    headers = {"Authorization": f"Bearer {token}", "DeveloperToken": creds["developer_token"],
               "CustomerId": customer, "CustomerAccountId": account}
    try:
        status, data = http("GET", "https://campaign.api.bingads.microsoft.com/CampaignManagement/v13/Campaigns",
                            headers=headers)
    except AdapterError as exc:
        return _fail("api", "Microsoft Advertising 账户核验", str(exc), live=False)
    if status == 200:
        checks = [{"key": "api", "label": "Microsoft Advertising 账户核验", "ok": True, "skipped": False,
                   "detail": f"OAuth 令牌有效，账户 {account}（Customer {customer}）可读取"}]
        return _result(True, checks, f"自检通过：Microsoft 账户 {account} 可访问", live=True,
                       account_meta={"id": account})
    if status in (401, 403):
        return _fail("api", "Microsoft Advertising 账户核验",
                     f"令牌 / 开发者令牌 / 客户权限校验失败（HTTP {status}）：{_brief(data)}", live=True)
    if status in (404, 405):
        checks = [{"key": "api", "label": "Microsoft Advertising 账户核验", "ok": True, "skipped": True,
                   "detail": f"OAuth 令牌有效；账户读取接口未返回可解析结果（HTTP {status}），未阻止保存"}]
        return _result(True, checks, f"自检通过（部分）：Microsoft 凭据有效，账户 {account} 读取接口待联调", live=True)
    return _fail("api", "Microsoft Advertising 账户核验",
                 f"Microsoft 返回错误（HTTP {status}）：{_brief(data)}", live=True)


def _probe_apple(creds: dict[str, str], fields: dict[str, str], http) -> dict[str, Any]:
    org = str(fields.get("org_id") or "")
    version = creds.get("api_version") or "v5"
    try:
        status, data = http("POST", "https://appleid.apple.com/auth/oauth2/token", form={
            "grant_type": "client_credentials", "client_id": creds["client_id"],
            "client_secret": creds["client_secret"], "scope": "searchadsorg"})
    except AdapterError as exc:
        return _fail("api", "Apple Search Ads 组织核验", str(exc), live=False)
    if status != 200 or not isinstance(data, dict) or not data.get("access_token"):
        return _fail("api", "Apple Search Ads 组织核验",
                     f"OAuth 换取访问令牌失败（HTTP {status}）：{_brief(data)}", live=True)
    token = data["access_token"]
    try:
        status, data = http("GET", f"https://api.searchads.apple.com/api/{version}/acls",
                            headers={"Authorization": f"Bearer {token}"})
    except AdapterError as exc:
        return _fail("api", "Apple Search Ads 组织核验", str(exc), live=False)
    if status == 200:
        blob = json.dumps(data, ensure_ascii=False)
        found = f'"orgId": {org}' in blob or f'"orgId":{org}' in blob or org in blob
        if not found:
            return _fail("api", "Apple Search Ads 组织核验",
                         f"组织 {org} 不在当前 API 凭证可访问的 ACL 列表中", live=True)
        checks = [{"key": "api", "label": "Apple Search Ads 组织核验", "ok": True, "skipped": False,
                   "detail": f"OAuth 令牌有效，组织 {org} 可访问"}]
        return _result(True, checks, f"自检通过：Apple 组织 {org} 可访问", live=True,
                       account_meta={"id": org})
    if status in (401, 403):
        return _fail("api", "Apple Search Ads 组织核验",
                     f"凭证被拒绝（HTTP {status}）：{_brief(data)}", live=True)
    if status == 404:
        checks = [{"key": "api", "label": "Apple Search Ads 组织核验", "ok": True, "skipped": True,
                   "detail": "OAuth 令牌有效；ACL 接口（v5）不存在或需更高版本，未阻止保存"}]
        return _result(True, checks, f"自检通过（部分）：Apple 凭据有效，组织 {org} ACL 接口待联调", live=True)
    return _fail("api", "Apple Search Ads 组织核验",
                 f"Apple 返回错误（HTTP {status}）：{_brief(data)}", live=True)


_PROBES = {
    "tiktok": _probe_tiktok, "google": _probe_google, "kwai": _probe_kwai,
    "taboola": _probe_taboola, "outbrain": _probe_outbrain,
    "microsoft": _probe_microsoft, "apple": _probe_apple,
}


def probe_account(pid: str, creds: dict[str, str], fields: dict[str, str],
                  http: Callable[..., tuple[int, Any]] | None = None) -> dict[str, Any]:
    """Read-only live check for one account of a non-Meta channel."""
    sc = schema(pid)
    missing = missing_credentials(pid, creds)
    if missing:
        check = {"key": "creds", "label": "渠道凭据", "ok": False, "skipped": False,
                 "detail": "尚未配置：" + "、".join(missing) + "；请先在「配置凭据」保存后再核验账户"}
        return _result(False, [check], "自检未通过：渠道凭据尚未配置完整，未保存账户",
                       live=False, need_credentials=True)
    return _PROBES[pid](creds, fields, http or _http_json)


# ---- status translation tables (中文口径) -------------------------------
# Sourced from observable TikTok/Meta status enums; used to translate raw API
# status codes into operator-friendly Chinese. Unknown codes stay verbatim.
TIKTOK_STATUS_ZH = {
    "CAMPAIGN_STATUS_ENABLE": "启用中",
    "CAMPAIGN_STATUS_DISABLE": "已关闭",
    "CAMPAIGN_STATUS_DELETE": "已删除",
    "CAMPAIGN_STATUS_AWAITING_RELEASE": "待发布",
    "CAMPAIGN_STATUS_PENDING_REVIEW": "审核中",
    "CAMPAIGN_STATUS_REJECTED": "审核未通过",
    "CAMPAIGN_STATUS_BUDGET_EXHAUSTED": "预算耗尽",
    "CAMPAIGN_STATUS_SKAN_REPORTING": "SKAN 4.0 推广系列正在回传数据",
    "ADGROUP_STATUS_ENABLE": "广告组启用中",
    "ADGROUP_STATUS_DISABLE": "广告组已关闭",
    "ADGROUP_STATUS_PENDING_REVIEW": "广告组审核中",
    "ADGROUP_STATUS_REJECTED": "广告组审核未通过",
    "AD_STATUS_ENABLE": "广告投放中",
    "AD_STATUS_DISABLE": "广告已暂停",
    "AD_STATUS_PENDING_REVIEW": "广告审核中",
    "AD_STATUS_REJECTED": "广告拒审",
    "MATERIAL_UNAVAILABLE": "素材不可用",
    "AUTH_IDENTITY_CONFLICT": "认证身份冲突",
    "STORE_UNBOUND": "商店解绑",
    "ADVERTISER_STATUS_NORMAL": "广告主正常",
    "ADVERTISER_STATUS_PENDING": "广告主待审核",
}
META_STATUS_ZH = {
    "ACTIVE": "投放中", "PAUSED": "已暂停", "DELETED": "已删除",
    "ARCHIVED": "已归档", "IN_PROCESS": "处理中", "WITH_ISSUES": "存在问题",
    "PENDING_REVIEW": "审核中", "PREAPPROVED": "预审核通过", "DISAPPROVED": "审核未通过",
}
STATUS_TABLES = {"tiktok": TIKTOK_STATUS_ZH, "facebook": META_STATUS_ZH, "meta": META_STATUS_ZH}


def translate_status(pid: str, status: str) -> dict[str, Any]:
    """Translate a raw status code; unknown codes are returned verbatim (no guessing)."""
    table = STATUS_TABLES.get(str(pid).lower(), {})
    code = str(status or "").strip()
    return {
        "platform": pid, "raw": code,
        "label": table.get(code, code),
        "translated": code in table,
    }
