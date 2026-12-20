"""Static option lists for the creation form.

Values follow the public Facebook Marketing API vocabulary. These lists are
local conveniences; the form also accepts raw API values in the JSON editor.
"""
from __future__ import annotations

from typing import Any

COUNTRIES: list[tuple[str, str]] = [
    ("CN", "中国"),     ("HK", "中国香港"),     ("MO", "中国澳门"),     ("TW", "中国台湾"),     ("JP", "日本"),
    ("KR", "韩国"),     ("US", "美国"),     ("CA", "加拿大"),     ("GB", "英国"),     ("AU", "澳大利亚"),
    ("NZ", "新西兰"),     ("DE", "德国"),     ("FR", "法国"),     ("IT", "意大利"),     ("ES", "西班牙"),
    ("PT", "葡萄牙"),     ("NL", "荷兰"),     ("BE", "比利时"),     ("CH", "瑞士"),     ("SE", "瑞典"),
    ("NO", "挪威"),     ("FI", "芬兰"),     ("DK", "丹麦"),     ("RU", "俄罗斯"),     ("UA", "乌克兰"),
    ("PL", "波兰"),     ("CZ", "捷克"),     ("AT", "奥地利"),     ("HU", "匈牙利"),     ("RO", "罗马尼亚"),
    ("TR", "土耳其"),     ("IL", "以色列"),     ("AE", "阿联酋"),     ("SA", "沙特阿拉伯"),     ("IN", "印度"),
    ("ID", "印度尼西亚"),     ("MY", "马来西亚"),     ("SG", "新加坡"),     ("TH", "泰国"),     ("VN", "越南"),
    ("PH", "菲律宾"),     ("KH", "柬埔寨"),     ("MM", "缅甸"),     ("BD", "孟加拉国"),     ("LK", "斯里兰卡"),
    ("NP", "尼泊尔"),     ("PK", "巴基斯坦"),     ("IR", "伊朗"),     ("EG", "埃及"),     ("ZA", "南非"),
    ("NG", "尼日利亚"),     ("KE", "肯尼亚"),     ("MA", "摩洛哥"),     ("TN", "突尼斯"),     ("DZ", "阿尔及利亚"),
    ("AR", "阿根廷"),     ("BR", "巴西"),     ("CL", "智利"),     ("CO", "哥伦比亚"),     ("PE", "秘鲁"),
    ("MX", "墨西哥"),     ("CU", "古巴"),     ("VE", "委内瑞拉"),     ("UY", "乌拉圭"),     ("PA", "巴拿马"),
    ("CR", "哥斯达黎加"),     ("DO", "多米尼加"),     ("PR", "波多黎各"),     ("JM", "牙买加"),     ("IS", "冰岛"),
    ("GR", "希腊"),     ("IE", "爱尔兰"),     ("LU", "卢森堡"),     ("MC", "摩纳哥"),     ("LI", "列支敦士登"),
    ("MT", "马耳他"),     ("CY", "塞浦路斯"),     ("HR", "克罗地亚"),     ("RS", "塞尔维亚"),     ("BG", "保加利亚"),
    ("SK", "斯洛伐克"),     ("SI", "斯洛文尼亚"),     ("EE", "爱沙尼亚"),     ("LV", "拉脱维亚"),     ("LT", "立陶宛"),
    ("BY", "白俄罗斯"),     ("KZ", "哈萨克斯坦"),     ("UZ", "乌兹别克斯坦"),     ("QA", "卡塔尔"),     ("KW", "科威特"),
    ("OM", "阿曼"),     ("JO", "约旦"),     ("LB", "黎巴嫩"),     ("SY", "叙利亚"),     ("IQ", "伊拉克"),
    ("AF", "阿富汗"),     ("MN", "蒙古"),     ("LA", "老挝"),     ("BN", "文莱"), ]

LOCALES_FALLBACK: list[dict[str, str]] = [
    {"key": "6", "name": "英语（美国）"},
    {"key": "5", "name": "英语（英国）"},
    {"key": "20", "name": "中文（简体）"},
    {"key": "21", "name": "中文（繁体）"},
    {"key": "3", "name": "日语"},
    {"key": "4", "name": "韩语"},
    {"key": "7", "name": "西班牙语"},
    {"key": "8", "name": "法语"},
    {"key": "9", "name": "德语"},
    {"key": "10", "name": "葡萄牙语（巴西）"},
    {"key": "11", "name": "意大利语"},
    {"key": "12", "name": "阿拉伯语"},
    {"key": "13", "name": "俄语"},
    {"key": "14", "name": "泰语"},
    {"key": "15", "name": "越南语"},
    {"key": "16", "name": "印尼语"},
    {"key": "17", "name": "土耳其语"},
    {"key": "18", "name": "印地语"},
    {"key": "19", "name": "马来语"},
]

OBJECTIVES: list[dict[str, str]] = [
    {"value": "OUTCOME_SALES", "label": "销售（转化）"},
    {"value": "OUTCOME_LEADS", "label": "潜在客户"},
    {"value": "OUTCOME_TRAFFIC", "label": "流量"},
    {"value": "OUTCOME_ENGAGEMENT", "label": "互动"},
    {"value": "OUTCOME_AWARENESS", "label": "知名度"},
    {"value": "OUTCOME_APP_PROMOTION", "label": "应用推广"},
]

PERFORMANCE_GOALS: list[dict[str, str]] = [
    {"value": "MAXIMIZE_CONVERSIONS", "label": "转化量最大化"},
    {"value": "MAXIMIZE_VALUE", "label": "转化价值最大化"},
]

OPTIMIZATION_GOALS: list[dict[str, str]] = [
    {"value": "OFFSITE_CONVERSIONS", "label": "转化量"},
    {"value": "VALUE", "label": "转化价值"},
    {"value": "CONVERSATIONS", "label": "会话 / 消息互动"},
    {"value": "LINK_CLICKS", "label": "链接点击量"},
    {"value": "LANDING_PAGE_VIEWS", "label": "落地页浏览量"},
    {"value": "LEAD_GENERATION", "label": "潜在客户"},
    {"value": "QUALITY_LEAD", "label": "优质潜在客户"},
    {"value": "QUALITY_CALL", "label": "优质通话"},
    {"value": "IMPRESSIONS", "label": "展示次数"},
    {"value": "REACH", "label": "覆盖人数"},
    {"value": "POST_ENGAGEMENT", "label": "帖子互动"},
    {"value": "PAGE_LIKES", "label": "主页赞"},
    {"value": "THRUPLAY", "label": "ThruPlay 观看"},
    {"value": "VIDEO_VIEWS", "label": "视频观看"},
    {"value": "APP_INSTALLS", "label": "应用安装"},
    {"value": "EVENT_RESPONSES", "label": "活动响应"},
    {"value": "REPLIES", "label": "消息回复"},
    {"value": "AD_RECALL_LIFT", "label": "广告回想度提升"},
]

BID_STRATEGIES: list[dict[str, str]] = [
    {"value": "LOWEST_COST_WITHOUT_CAP", "label": "最高数量或价值"},
    {"value": "COST_CAP", "label": "单次成效费用目标"},
    {"value": "LOWEST_COST_WITH_MIN_ROAS", "label": "广告花费回报目标"},
    {"value": "LOWEST_COST_WITH_BID_CAP", "label": "竞价上限"},
]

BILLING_EVENTS: list[dict[str, str]] = [
    {"value": "IMPRESSIONS", "label": "展示次数"},
    {"value": "LINK_CLICKS", "label": "链接点击"},
    {"value": "POST_ENGAGEMENT", "label": "帖子互动"},
    {"value": "THRUPLAY", "label": "ThruPlay 观看"},
    {"value": "PAGE_LIKES", "label": "主页赞"},
    {"value": "APP_INSTALLS", "label": "应用安装"},
    {"value": "OFFER_CLAIMS", "label": "优惠领取"},
]

DESTINATION_TYPES: list[dict[str, str]] = [
    {"value": "WEBSITE", "label": "网站（WEBSITE）"},
    {"value": "APP", "label": "应用（APP）"},
    {"value": "MESSENGER", "label": "Messenger（MESSENGER）"},
    {"value": "WHATSAPP", "label": "WhatsApp（WHATSAPP）"},
    {"value": "INSTAGRAM_DIRECT", "label": "Instagram 私信（INSTAGRAM_DIRECT）"},
    {"value": "ON_POST", "label": "帖子互动（ON_POST）"},
    {"value": "ON_PAGE", "label": "主页（ON_PAGE）"},
    {"value": "ON_VIDEO", "label": "视频（ON_VIDEO）"},
    {"value": "ON_EVENT", "label": "活动（ON_EVENT）"},
    {"value": "SHOP_AUTOMATIC", "label": "商店（SHOP_AUTOMATIC）"},
]

SPECIAL_AD_CATEGORIES: list[dict[str, str]] = [
    {"value": "HOUSING", "label": "住房"},
    {"value": "EMPLOYMENT", "label": "就业"},
    {"value": "CREDIT", "label": "信贷"},
    {"value": "ISSUES_ELECTIONS_POLITICS", "label": "社会议题 / 选举 / 政治"},
    {"value": "ONLINE_GAMBLING_AND_GAMING", "label": "在线赌博与游戏"},
    {"value": "FINANCIAL_PRODUCTS_SERVICES", "label": "金融产品与服务"},
]

# Ad set attribution_spec presets (Graph API: list of {event_type, window_days})
ATTRIBUTION_SPECS: list[dict[str, Any]] = [
    {"value": "7d_click_1d_view", "label": "7 天点击 + 1 天浏览",
     "spec": [{"event_type": "CLICK_THROUGH", "window_days": 7}, {"event_type": "VIEW_THROUGH", "window_days": 1}]},
    {"value": "7d_click", "label": "仅 7 天点击",
     "spec": [{"event_type": "CLICK_THROUGH", "window_days": 7}]},
    {"value": "1d_click_1d_view", "label": "1 天点击 + 1 天浏览",
     "spec": [{"event_type": "CLICK_THROUGH", "window_days": 1}, {"event_type": "VIEW_THROUGH", "window_days": 1}]},
    {"value": "1d_click", "label": "仅 1 天点击",
     "spec": [{"event_type": "CLICK_THROUGH", "window_days": 1}]},
    {"value": "1d_view", "label": "仅 1 天浏览",
     "spec": [{"event_type": "VIEW_THROUGH", "window_days": 1}]},
]

AUDIENCE_SUBTYPES: dict[str, str] = {
    "CUSTOM": "自定义名单",
    "WEBSITE": "网站访客",
    "APP": "应用用户",
    "OFFLINE_CONVERSION": "离线转化",
    "ENGAGEMENT": "互动受众",
    "VIDEO": "视频观众",
    "LEAD": "潜在客户",
    "LOOKALIKE": "相似受众",
    "PRIMARY": "主要受众",
    "BAG_OF_ACCOUNTS": "账户组合",
    "MEASUREMENT": "衡量受众",
    "REGULATED_CATEGORIES_AUDIENCE": "受监管类别受众",
}

CONVERSION_EVENTS: list[dict[str, str]] = [
    {"value": "ADD_TO_CART", "label": "加入购物车"},
    {"value": "INITIATED_CHECKOUT", "label": "发起结账"},
    {"value": "COMPLETE_REGISTRATION", "label": "完成注册"},
    {"value": "START_TRIAL", "label": "开始试用"},
    {"value": "CONTENT_VIEW", "label": "查看内容"},
    {"value": "PURCHASE", "label": "购物"},
    {"value": "SUBSCRIBE", "label": "订阅"},
    {"value": "OTHER", "label": "其他（自定义事件）"},
]

CALL_TO_ACTIONS: list[dict[str, str]] = [
    {"value": "NO_BUTTON", "label": "无按钮"},
    {"value": "APPLY_NOW", "label": "立即申请"},
    {"value": "BOOK_NOW", "label": "立即预定"},
    {"value": "BUY_TICKETS", "label": "购票"},
    {"value": "CONTACT_US", "label": "联系我们"},
    {"value": "DOWNLOAD", "label": "下载"},
    {"value": "GET_OFFER", "label": "领取优惠"},
    {"value": "GET_QUOTE", "label": "立即询价"},
    {"value": "GET_SHOWTIMES", "label": "查看场次信息"},
    {"value": "LISTEN_NOW", "label": "立即收听"},
    {"value": "LEARN_MORE", "label": "详细了解"},
    {"value": "ORDER_NOW", "label": "立即订购"},
    {"value": "PLAY_GAME", "label": "玩游戏"},
    {"value": "REQUEST_TIME", "label": "预约时间"},
    {"value": "SEE_MENU", "label": "查看菜单"},
    {"value": "SHOP_NOW", "label": "去逛逛"},
    {"value": "SIGN_UP", "label": "立即注册"},
    {"value": "SUBSCRIBE", "label": "订阅"},
    {"value": "WATCH_MORE", "label": "更多视频"},
]

DEVICE_PLATFORMS: list[dict[str, str]] = [
    {"value": "all", "label": "所有设备"},
    {"value": "mobile", "label": "移动设备"},
    {"value": "desktop", "label": "桌面设备"},
]

USER_OS: list[dict[str, str]] = [
    {"value": "all", "label": "所有移动设备"},
    {"value": "Android", "label": "仅限 Android 设备"},
    {"value": "iOS", "label": "仅限 iOS 设备"},
]

GENDERS: list[dict[str, str]] = [
    {"value": "all", "label": "不限"},
    {"value": "1", "label": "男性"},
    {"value": "2", "label": "女性"},
]

PACING_TYPES: list[dict[str, str]] = [
    {"value": "standard", "label": "标准"},
    {"value": "no_pacing", "label": "加速"},
]

PUBLISHER_PLATFORMS: list[dict[str, str]] = [
    {"value": "facebook", "label": "Facebook"},
    {"value": "instagram", "label": "Instagram"},
    {"value": "audience_network", "label": "Audience Network"},
    {"value": "messenger", "label": "Messenger"},
    {"value": "threads", "label": "Threads"},
]

# Position groups keyed by publisher platform. Labels are UI text; values are
# Graph API position keys stored in targeting.<platform>_positions.
POSITIONS: dict[str, list[dict[str, str]]] = {
    "facebook": [
        {"value": "feed", "label": "Facebook 动态"},
        {"value": "right_hand_column", "label": "Facebook 右边栏"},
        {"value": "marketplace", "label": "Facebook Marketplace"},
        {"value": "story", "label": "Facebook 快拍"},
        {"value": "search", "label": "Facebook 搜索结果"},
        {"value": "instream_video", "label": "Facebook Reels 插播位"},
        {"value": "facebook_reels", "label": "Facebook Reels"},
        {"value": "facebook_reels_overlay", "label": "Facebook Reels 内嵌广告"},
        {"value": "profile_feed", "label": "Facebook 主页动态"},
        {"value": "notification", "label": "Facebook 通知"},
    ],
    "instagram": [
        {"value": "stream", "label": "Instagram 动态"},
        {"value": "story", "label": "Instagram 快拍"},
        {"value": "explore", "label": "Instagram 探索"},
        {"value": "explore_home", "label": "Instagram 探索首页"},
        {"value": "reels", "label": "Instagram Reels"},
        {"value": "profile_feed", "label": "Instagram 主页动态"},
        {"value": "ig_search", "label": "Instagram 搜索结果"},
        {"value": "profile_reels", "label": "Instagram 主页 Reels"},
    ],
    "audience_network": [
        {"value": "classic", "label": "Audience Network 原生、横幅和插屏版位"},
        {"value": "rewarded_video", "label": "Audience Network 激励视频广告位"},
    ],
    "messenger": [
        {"value": "story", "label": "Messenger 快拍"},
    ],
    "threads": [
        {"value": "threads_stream", "label": "Threads 动态"},
    ],
}

CREATIVE_TYPES: list[dict[str, str]] = [
    {"value": "image", "label": "图片广告"},
    {"value": "video", "label": "视频广告"},
    {"value": "post", "label": "现有帖子"},
]


def all_meta() -> dict[str, Any]:
    return {
        "countries": [{"value": c, "label": n} for c, n in COUNTRIES],
        "objectives": OBJECTIVES,
        "performance_goals": PERFORMANCE_GOALS,
        "optimization_goals": OPTIMIZATION_GOALS,
        "bid_strategies": BID_STRATEGIES,
        "billing_events": BILLING_EVENTS,
        "destination_types": DESTINATION_TYPES,
        "special_ad_categories": SPECIAL_AD_CATEGORIES,
        "attribution_specs": ATTRIBUTION_SPECS,
        "audience_subtypes": AUDIENCE_SUBTYPES,
        "conversion_events": CONVERSION_EVENTS,
        "call_to_actions": CALL_TO_ACTIONS,
        "device_platforms": DEVICE_PLATFORMS,
        "user_os": USER_OS,
        "genders": GENDERS,
        "pacing_types": PACING_TYPES,
        "publisher_platforms": PUBLISHER_PLATFORMS,
        "positions": POSITIONS,
        "creative_types": CREATIVE_TYPES,
        "locales_fallback": LOCALES_FALLBACK,
    }
