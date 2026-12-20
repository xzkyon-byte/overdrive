"""Conversions API signal audits (stdlib only).

Two modes, kept strictly separate:

1. ``audit_config`` is an offline checklist over the operator's own CAPI
   integration description. It never invents an EMQ score.
2. ``audit_online`` performs a READ-ONLY Graph API call to Meta's Dataset
   Quality API and reports the actual ``composite_score``. Missing fields and
   API errors are returned as ``unavailable`` with a reason, never as 0.

No event payload, PII or token is stored by this module.
"""
from __future__ import annotations

import json
from typing import Any

from .client import make_client
from .config import Settings, require_live_credentials

GOAL_EMQ = 6.0
GOAL_COVERAGE = 75.0

# Meta's 2026 match-key priority: email and click ID are high priority;
# phone is medium priority (do not treat it as equal to email/fbc).
MATCH_KEYS: list[dict[str, str]] = [
    {"id": "em", "label": "邮箱 em", "priority": "high", "hash": "SHA-256（小写去空格后）"},
    {"id": "fbc", "label": "点击 ID fbc", "priority": "high", "hash": "不哈希（fb.1.{ts}.{fbclid}）"},
    {"id": "ph", "label": "电话 ph", "priority": "medium", "hash": "SHA-256（仅数字+国家码）"},
    {"id": "external_id", "label": "外部客户 ID", "priority": "medium", "hash": "SHA-256（两端一致）"},
    {"id": "fbp", "label": "浏览器 ID fbp", "priority": "medium", "hash": "不哈希（_fbp cookie）"},
    {"id": "client_ip_address", "label": "真实客户端 IP", "priority": "medium", "hash": "不哈希（用户 IP，非服务器 IP）"},
    {"id": "client_user_agent", "label": "客户端 UA", "priority": "medium", "hash": "不哈希（原样透传）"},
    {"id": "fn", "label": "名 fn", "priority": "low", "hash": "SHA-256"},
    {"id": "ln", "label": "姓 ln", "priority": "low", "hash": "SHA-256"},
    {"id": "ct", "label": "城市 ct", "priority": "low", "hash": "SHA-256"},
    {"id": "st", "label": "州/省 st", "priority": "low", "hash": "SHA-256"},
    {"id": "zp", "label": "邮编 zp", "priority": "low", "hash": "SHA-256"},
    {"id": "country", "label": "国家 country", "priority": "low", "hash": "SHA-256（ISO 3166-1 alpha-2）"},
]

ACTION_SOURCES = ["website", "app", "offline", "email", "chat", "phone_call",
                  "physical_store", "system_generated", "business_extensions", "other"]

FIELDS = ("web{event_name,event_match_quality{composite_score,diagnostics,"
          "match_key_feedback{identifier,coverage{percentage}}},event_coverage,"
          "dedup_key_feedback,data_freshness,value_diagnostics}")

UNAVAILABLE = "unavailable"


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": UNAVAILABLE, "reason": reason}


def normalize_config(raw: Any) -> dict[str, Any]:
    """Coerce operator input into a safe, boolean-only review shape.

    Only booleans representing "is this parameter sent" are kept. No PII,
    hash values or event payloads are accepted or persisted.
    """
    cfg = raw if isinstance(raw, dict) else {}
    raw_events = cfg.get("events") if isinstance(cfg.get("events"), list) else []
    events: list[dict[str, Any]] = []
    for item in raw_events:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        source = str(item.get("action_source") or "website").strip().lower()
        raw_ud = item.get("user_data") if isinstance(item.get("user_data"), dict) else {}
        user_data = {k["id"]: bool(raw_ud.get(k["id"])) for k in MATCH_KEYS}
        user_data["event_source_url"] = bool(item.get("event_source_url") or raw_ud.get("event_source_url"))
        events.append({
            "name": name[:120],
            "action_source": source if source in ACTION_SOURCES else "other",
            "event_id_shared": bool(item.get("event_id_shared")),
            "test_event_code": str(item.get("test_event_code") or "").strip()[:80],
            "upload_frequency": str(item.get("upload_frequency") or "").strip()[:40],
            "user_data": user_data,
        })
    return {
        "dataset_id": str(cfg.get("dataset_id") or "").strip(),
        "agent_name": str(cfg.get("agent_name") or "").strip()[:80],
        "events": events[:60],
    }


def _check(checks: list, cid: str, title: str, status: str,
           detail: str, recommendation: str) -> None:
    checks.append({"id": cid, "title": title, "status": status,
                   "detail": detail, "recommendation": recommendation})


def audit_config(raw: Any) -> dict[str, Any]:
    """Offline checklist. Never returns an estimated EMQ number."""
    cfg = normalize_config(raw)
    checks: list[dict[str, str]] = []
    events = cfg["events"]

    if cfg["dataset_id"]:
        _check(checks, "dataset_id", "Dataset（Pixel）ID", "pass",
               f"已填写 {cfg['dataset_id']}", "在线只读探测时会作为 dataset_id 传入")
    else:
        _check(checks, "dataset_id", "Dataset（Pixel）ID", UNAVAILABLE,
               "未填写，无法做在线只读探测",
               "在 Events Manager → 数据源中复制 Pixel ID；离线清单仍可用")

    if not events:
        _check(checks, "events", "CAPI 事件清单", UNAVAILABLE,
               "尚未填写任何事件", "至少登记优化事件（通常是 Purchase）后再自检")

    for idx, ev in enumerate(events, start=1):
        prefix = f"e{idx}"
        name = ev["name"]
        source = ev["action_source"]
        ud = ev["user_data"]

        _check(checks, f"{prefix}.action_source", f"{name} · action_source",
               "pass" if source and source != "other" else "warn",
               f"当前为 {source}",
               "网站事件必须如实填 website；其他来源按实际情况选择，不要为了省事全填 website")

        if source == "website":
            for key, label in (("event_source_url", "event_source_url"),
                               ("client_user_agent", "client_user_agent")):
                present = bool(ud.get(key))
                _check(checks, f"{prefix}.{key}", f"{name} · {label}",
                       "pass" if present else "fail",
                       "已声明发送" if present else "未声明发送",
                       "Meta 要求网站事件携带该参数（2026-10 参数文档）")

        dedup = ev["event_id_shared"]
        _check(checks, f"{prefix}.dedup", f"{name} · 去重键 event_id",
               "pass" if dedup else "fail",
               "Pixel 与 CAPI 共用 event_id" if dedup else "未确认共用 event_id",
               "两端必须同时发送相同的 event_name + event_id，否则会重复计数并拉低事件覆盖率")

        for key in ("em", "fbc"):
            present = bool(ud.get(key))
            meta = next(m for m in MATCH_KEYS if m["id"] == key)
            _check(checks, f"{prefix}.{key}", f"{name} · {meta['label']}（高优先）",
                   "pass" if present else "warn",
                   "已发送" if present else "未发送",
                   "这是提升 EMQ 最有效的两个键；" + meta["hash"])

        missing_medium = [m for m in MATCH_KEYS
                          if m["priority"] == "medium" and not ud.get(m["id"])
                          and m["id"] not in ("event_source_url",)]
        if missing_medium:
            _check(checks, f"{prefix}.medium", f"{name} · 中优先匹配键", "warn",
                   "缺失：" + "、".join(m["label"] for m in missing_medium[:6]),
                   "在合规前提下补充 phone / external_id / fbp / IP / UA，并注意哈希规范化")
        else:
            _check(checks, f"{prefix}.medium", f"{name} · 中优先匹配键", "pass",
                   "中优先键齐全", "保持")

        if ev["test_event_code"]:
            _check(checks, f"{prefix}.test_code", f"{name} · test_event_code", "warn",
                   f"仍填有 {ev['test_event_code']}",
                   "生产环境必须移除 test_event_code，否则事件不会进入正式归因")
        else:
            _check(checks, f"{prefix}.test_code", f"{name} · test_event_code", "pass",
                   "未设置", "保持")

        freq = ev["upload_frequency"]
        if freq == "real_time":
            _check(checks, f"{prefix}.freshness", f"{name} · 数据新鲜度", "pass",
                   "real_time", "保持")
        elif freq:
            _check(checks, f"{prefix}.freshness", f"{name} · 数据新鲜度", "warn",
                   f"当前 {freq}", "尽量接近实时上传；延迟会削弱归因与优化")
        else:
            _check(checks, f"{prefix}.freshness", f"{name} · 数据新鲜度", UNAVAILABLE,
                   "未填写", "在线只读探测可读取 data_freshness")

    counts = {s: sum(1 for c in checks if c["status"] == s)
              for s in ("pass", "warn", "fail", UNAVAILABLE)}
    return {
        "available": True,
        "mode": "config_checklist",
        "config": cfg,
        "checks": checks,
        "summary": counts,
        "emq": _unavailable("离线清单不估算 EMQ；请执行只读在线探测读取真实 composite_score"),
        "note": ("清单依据 Meta 2026 参数文档与 Dataset Quality API 字段整理；"
                 "仅为自查提示，不代表 Meta 的判定结果。"),
    }


def _num(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip().rstrip("%"))
        except ValueError:
            return None
    return None


def _first_num(obj: Any, *keys: str) -> float | None:
    if not isinstance(obj, dict):
        return None
    for key in keys:
        val = _num(obj.get(key))
        if val is not None:
            return val
    return None


def _match_keys(emq: dict) -> list[dict[str, Any]]:
    raw = emq.get("match_key_feedback")
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        cov = item.get("coverage")
        pct = _first_num(cov, "percentage") if isinstance(cov, dict) else _num(cov)
        out.append({
            "identifier": str(item.get("identifier") or ""),
            "coverage_pct": round(pct, 2) if pct is not None else None,
        })
    return out


def _diagnostics(emq: dict) -> list[dict[str, Any]]:
    raw = emq.get("diagnostics")
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:20]:
        if not isinstance(item, dict):
            continue
        out.append({
            "name": str(item.get("name") or ""),
            "description": str(item.get("description") or "")[:500],
            "solution": str(item.get("solution") or "")[:500],
        })
    return out


def _parse_event(item: dict) -> dict[str, Any]:
    emq_raw = item.get("event_match_quality")
    emq = emq_raw if isinstance(emq_raw, dict) else {}
    score = _first_num(emq, "composite_score")
    keys = _match_keys(emq)
    diags = _diagnostics(emq)

    if score is None:
        score_status = UNAVAILABLE
        score_reason = "API 未返回 composite_score（非网站事件可能没有 EMQ）"
    elif score >= GOAL_EMQ:
        score_status, score_reason = "pass", f"≥ 推荐线 {GOAL_EMQ:.1f}"
    elif score >= 3.0:
        score_status, score_reason = "warn", f"低于推荐线 {GOAL_EMQ:.1f}；>3.0 才可用于转化提升研究"
    else:
        score_status, score_reason = "fail", f"远低于推荐线 {GOAL_EMQ:.1f}"

    coverage = item.get("event_coverage")
    cover_pct = _first_num(coverage, "percentage", "coverage_percentage")
    cover_goal = _first_num(coverage, "goal_percentage")
    if cover_pct is None:
        coverage_out = _unavailable("API 未返回事件覆盖率")
    else:
        coverage_out = {
            "status": "pass" if cover_pct >= (cover_goal or GOAL_COVERAGE) else "warn",
            "percentage": round(cover_pct, 2),
            "goal_percentage": cover_goal,
        }

    fresh = item.get("data_freshness")
    upload = ""
    if isinstance(fresh, dict):
        upload = str(fresh.get("upload_frequency") or "")
    fresh_out = {
        "status": "pass" if upload == "real_time" else ("warn" if upload else UNAVAILABLE),
        "upload_frequency": upload or None,
    }

    recommendations: list[str] = []
    if score_status in ("warn", "fail"):
        weak = [k["identifier"] for k in keys
                if k["coverage_pct"] is not None and k["coverage_pct"] < 80]
        if weak:
            recommendations.append("优先补齐低覆盖匹配键：" + "、".join(weak[:6]))
        if not keys:
            recommendations.append("读取 match_key_feedback 失败，请到 Events Manager 核对 Event Matching 页")
    if coverage_out.get("status") == "warn":
        recommendations.append(f"事件覆盖率 {coverage_out['percentage']}% 低于目标，检查 Pixel/CAPI 的 event_id 是否一致")
    if fresh_out["status"] == "warn":
        recommendations.append("上传频率非实时，检查批量上传延迟")
    for d in diags:
        if d["solution"]:
            recommendations.append(f"[{d['name']}] {d['solution']}")

    raw_summary = {k: item.get(k) for k in ("event_match_quality", "event_coverage",
                                            "dedup_key_feedback", "data_freshness",
                                            "value_diagnostics") if k in item}
    return {
        "event_name": str(item.get("event_name") or ""),
        "emq": {"score": round(score, 2) if score is not None else None,
                "status": score_status, "reason": score_reason,
                "match_keys": keys, "diagnostics": diags},
        "event_coverage": coverage_out,
        "data_freshness": fresh_out,
        "dedup_key_feedback": item.get("dedup_key_feedback")
        if isinstance(item.get("dedup_key_feedback"), (dict, list)) else None,
        "value_diagnostics": item.get("value_diagnostics")
        if isinstance(item.get("value_diagnostics"), list) else None,
        "recommendations": recommendations[:12],
        "raw": json.dumps(raw_summary, ensure_ascii=False)[:3000],
    }


def audit_online(settings: Settings, dataset_id: str,
                 agent_name: str = "", *, live: bool = False) -> dict[str, Any]:
    """READ-ONLY Dataset Quality API probe. No writes, no token persistence."""
    dataset_id = str(dataset_id or "").strip()
    if not dataset_id:
        return {"available": False, "mode": "online_readonly",
                "reason": "缺少 dataset_id（Pixel ID）", "events": []}
    if not live:
        return {"available": False, "mode": "online_readonly", "dry_run": True,
                "reason": "dry-run：未发送任何请求。勾选真实只读连接后才探测。",
                "request": {"endpoint": "dataset_quality",
                            "params": {"dataset_id": dataset_id, "fields": FIELDS,
                                       "agent_name": agent_name or None}},
                "events": []}
    try:
        require_live_credentials(settings)
    except Exception as exc:  # ConfigError 等
        return {"available": False, "mode": "online_readonly",
                "reason": f"本地缺少可用凭据：{exc}", "events": []}

    try:
        client = make_client(settings, live=True)
        data = client.get_dataset_quality(dataset_id, FIELDS, agent_name or None)
    except Exception as exc:
        return {"available": False, "mode": "online_readonly",
                "reason": f"Graph API 请求失败：{type(exc).__name__}: {exc}", "events": []}

    if not isinstance(data, dict) or data.get("dry_run"):
        return {"available": False, "mode": "online_readonly",
                "reason": "客户端仍处于 dry-run，未返回真实数据", "events": []}

    web = data.get("web")
    if not isinstance(web, list) or not web:
        return {"available": True, "mode": "online_readonly", "dataset_id": dataset_id,
                "reason": "API 未返回 web 事件：可能没有网站事件或凭据缺少 Use events dataset 权限",
                "events": [], "raw": json.dumps(data, ensure_ascii=False)[:2000]}

    events = [_parse_event(item) for item in web if isinstance(item, dict)]
    statuses = [e["emq"]["status"] for e in events]
    return {
        "available": True,
        "mode": "online_readonly",
        "dataset_id": dataset_id,
        "agent_name": agent_name or None,
        "events": events,
        "summary": {
            "total": len(events),
            "pass": statuses.count("pass"),
            "warn": statuses.count("warn"),
            "fail": statuses.count("fail"),
            UNAVAILABLE: statuses.count(UNAVAILABLE),
            "goal_emq": GOAL_EMQ,
            "goal_coverage": GOAL_COVERAGE,
        },
        "note": ("EMQ 为 0–10 分、按事件名计算，Meta 推荐 ≥6.0；仅网站事件有 EMQ。"
                 "事件覆盖率为 7 日均值，Meta 目标 75%。所有数字均来自本次只读 API 响应。"),
    }
