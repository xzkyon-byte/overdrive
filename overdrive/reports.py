"""Insights helpers: live sync, demo data and aggregations (stdlib only)."""
from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from typing import Any

from . import platforms as platform_hub
from .appstore import LocalStore
from .client import make_client
from .config import Settings, require_live_credentials


def _rng(*parts: str) -> random.Random:
    seed = hashlib.sha256("|".join(parts).encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


def sync_account_insights(store: LocalStore, settings: Settings, account_id: str,
                          since: str, until: str, level: str = "campaign") -> int:
    require_live_credentials(settings)
    client = make_client(settings, live=True)
    rows = client.get_insights(account_id, since=since, until=until, level=level)
    for row in rows:
        store.upsert_insight(row)
    return len(rows)


def generate_demo_insights(store: LocalStore, accounts: list[str] | None = None,
                           days: int = 7, seed: str = "demo",
                           platform: str = "facebook") -> int:
    """Deterministic sample data so reports/rules can be explored offline."""
    accounts = accounts or ["act_1000001", "act_1000002"]
    today = date.today()
    written = 0
    campaigns = ["北美_英语_W2A", "东南亚_泰语_Minis", "拉美_西语_端原生"]
    for account in accounts:
        for offset in range(days - 1, -1, -1):
            day = today - timedelta(days=offset)
            ds = day.isoformat()
            for c_index, campaign in enumerate(campaigns[: 2 + (len(account) % 2)]):
                rng = _rng(seed, account, ds, campaign)
                base_spend = rng.uniform(35, 160)
                # make one campaign expensive/losing to trigger sample rules
                if offset == 0 and c_index == 0:
                    base_spend = rng.uniform(210, 320)
                impressions = int(base_spend * rng.uniform(55, 90))
                clicks = int(impressions * rng.uniform(0.008, 0.03))
                conv = round(max(0.0, (base_spend / rng.uniform(8, 45))) if offset else 0.0, 2)
                revenue = round(conv * rng.uniform(5, 60), 2)
                created = (day - timedelta(days=2)).isoformat() + " 09:00:00"
                store.upsert_insight({
                    "account_id": account, "date": ds, "level": "campaign",
                    "entity_id": f"{account}_{c_index + 1}", "entity_name": campaign,
                    "parent_id": "", "spend": round(base_spend, 2), "impressions": impressions,
                    "clicks": clicks, "conversions": conv, "revenue": revenue,
                    "currency": "USD", "platform": platform or "facebook",
                    "entity_created_at": created,
                })
                written += 1
    return written


def _ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def _pct(now: float | None, base: float | None) -> float | None:
    if now is None or base is None or base == 0:
        return None
    return round((now - base) / base * 100, 1)


def decorate(row: dict[str, Any]) -> dict[str, Any]:
    spend = float(row.get("spend") or 0)
    clicks = int(row.get("clicks") or 0)
    impressions = int(row.get("impressions") or 0)
    conversions = float(row.get("conversions") or 0)
    revenue = float(row.get("revenue") or 0)
    reach = int(row.get("reach") or 0)
    raw_freq = float(row.get("frequency") or 0)
    freq = round(raw_freq, 2) if raw_freq else _ratio(impressions, reach)
    raw_cpm = float(row.get("cpm") or 0)
    cpm = round(raw_cpm, 2) if raw_cpm else _ratio(spend * 1000, impressions)
    out = {
        "spend": round(spend, 2), "impressions": impressions, "clicks": clicks,
        "conversions": round(conversions, 2), "revenue": round(revenue, 2),
        "reach": reach, "frequency": freq, "cpm": cpm,
        "ctr": _ratio(clicks * 100, impressions), "cpc": _ratio(spend, clicks),
        "cpa": _ratio(spend, conversions), "roas": _ratio(revenue, spend),
    }
    out.update({k: v for k, v in row.items() if k not in out})
    return out


def filter_options(store: LocalStore, account_ids: set[str] | list[str] | tuple[str, ...] | None = None) -> dict[str, Any]:
    """Distinct accounts / campaigns present in the local insights table.

    ``account_ids`` (optional) restricts everything to a tenant's accounts.
    """
    rows = store.insights()
    if account_ids is not None:
        allowed = {str(a) for a in account_ids}
        rows = [r for r in rows if str(r.get("account_id") or "") in allowed]
    accounts: dict[str, dict[str, Any]] = {}
    campaigns: dict[str, dict[str, Any]] = {}
    for r in rows:
        aid = str(r.get("account_id") or "")
        acc = accounts.setdefault(aid, {
            "account_id": aid, "currency": r.get("currency") or "USD",
            "rows": 0, "since": "", "until": "",
        })
        acc["rows"] += 1
        day = str(r.get("date") or "")
        if day:
            if not acc["since"] or day < acc["since"]:
                acc["since"] = day
            if not acc["until"] or day > acc["until"]:
                acc["until"] = day
        eid = str(r.get("entity_id") or "")
        if eid and (r.get("level") or "campaign") == "campaign":
            row = campaigns.setdefault(eid, {
                "entity_id": eid, "name": r.get("entity_name") or eid,
                "account_id": aid, "platform": str(r.get("platform") or "facebook"), "rows": 0,
            })
            row["rows"] += 1
    counts: dict[str, int] = {}
    for r in rows:
        pid = str(r.get("platform") or "facebook")
        counts[pid] = counts.get(pid, 0) + 1
    known = list(platform_hub.registry())
    seen = {p["id"] for p in known}
    platform_opts = [{"value": p["id"], "label": p["short"], "name": p["name"],
                      "rows": counts.get(p["id"], 0)} for p in known]
    for pid, n in sorted(counts.items()):
        if pid not in seen:
            platform_opts.append({"value": pid, "label": pid, "name": pid, "rows": n})
    return {
        "accounts": [accounts[k] for k in sorted(accounts)],
        "campaigns": sorted(campaigns.values(), key=lambda c: (c["name"], c["entity_id"])),
        "platforms": platform_opts,
    }


ORG_DIMENSIONS = {"project", "optimizer", "department"}
ORG_MARKERS = {"project": "#", "optimizer": "@", "department": "$"}


def _org_key(row: dict, dimension: str) -> str:
    """Extract an org dimension from tags embedded in entity_name.

    Convention: #项目 @优化师 $部门 anywhere in the campaign/ad name. When a
    marker is absent the row is bucketed as '(未标注)' rather than fabricating
    a person or project. Local-only stand-in for Mobgi's staff tables.
    """
    name = str(row.get("entity_name") or "")
    marker = ORG_MARKERS.get(dimension, "")
    if not marker:
        return ""
    for token in name.replace("_", " ").split():
        if token.startswith(marker) and len(token) > 1:
            return token[1:]
    return "(未标注)"


def summarize(store: LocalStore, *, since: str | None = None, until: str | None = None,
              group_by: str = "date", account_id: str | None = None,
              entity_id: str | None = None, platform: str | None = None,
              account_ids: set[str] | list[str] | tuple[str, ...] | None = None) -> dict[str, Any]:
    rows = store.insights(account_id=account_id, since=since, until=until, platform=platform)
    if account_ids is not None:
        allowed = {str(a) for a in account_ids}
        rows = [r for r in rows if str(r.get("account_id") or "") in allowed]
    if entity_id:
        rows = [r for r in rows if str(r.get("entity_id") or "") == str(entity_id)]
    groups: dict[str, dict[str, Any]] = {}
    for row in rows:
        if group_by == "campaign":
            key, name = row["entity_id"], row["entity_name"]
        elif group_by == "account":
            key, name = row["account_id"], row["account_id"]
        elif group_by in ORG_DIMENSIONS:
            key = _org_key(row, group_by)
            name = key
        else:
            key, name = row["date"], row["date"]
        bucket = groups.setdefault(key, {
            "key": key, "name": name, "level": row.get("level", "campaign"),
            "account_id": row["account_id"], "currency": row.get("currency") or "USD",
            "spend": 0.0, "impressions": 0, "clicks": 0, "conversions": 0.0, "revenue": 0.0,
        })
        if group_by == "account":
            bucket["currency"] = row.get("currency") or bucket["currency"]
        for field in ("spend", "impressions", "clicks", "conversions", "revenue"):
            bucket[field] += float(row.get(field) or 0)
    items = [decorate(b) for b in groups.values()]
    items.sort(key=lambda r: r["key"], reverse=(group_by == "date"))
    totals = decorate({
        "spend": sum(i["spend"] for i in items), "impressions": sum(i["impressions"] for i in items),
        "clicks": sum(i["clicks"] for i in items), "conversions": sum(i["conversions"] for i in items),
        "revenue": sum(i["revenue"] for i in items),
    })
    dates = sorted({r["date"] for r in rows})
    return {
        "group_by": group_by, "rows": items, "totals": totals,
        "date_range": {"since": since, "until": until},
        "available_dates": [dates[0], dates[-1]] if dates else None,
        "row_count": len(rows),
        "platform": platform or "",
        **({"org_dimension": group_by,
            "org_note": "本地无人员/部门表，按名称中的 #项目 @优化师 $部门 标记聚合；未标注归入“(未标注)”，不伪造归属。"
            } if group_by in ORG_DIMENSIONS else {}),
    }


def csv_lines(items: list[dict[str, Any]], fields: list[str] | None = None) -> str:
    import csv
    import io
    if not items:
        return ""
    fields = fields or ["key", "name", "spend", "impressions", "clicks", "conversions", "revenue",
                        "ctr", "cpc", "cpa", "roas"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for item in items:
        writer.writerow({k: ("" if item.get(k) is None else item.get(k)) for k in fields})
    return buf.getvalue()


def trend(store: LocalStore, *, account_id: str = "", entity_id: str = "",
          level: str = "", platform: str = "", days: int = 14,
          account_ids: set[str] | list[str] | tuple[str, ...] | None = None) -> dict[str, Any]:
    """Daily CPA / CPM / CTR / frequency series with conservative alert notes.

    Missing metrics stay ``None`` (unavailable) and never become 0. No API calls.
    """
    days = max(2, min(90, int(days or 14)))
    rows = store.insights(account_id=account_id or None, level=level or None,
                          platform=platform or None)
    if account_ids is not None:
        allowed = {str(a) for a in account_ids}
        rows = [r for r in rows if str(r.get("account_id") or "") in allowed]
    if entity_id:
        rows = [r for r in rows if str(r.get("entity_id") or "") == str(entity_id)]
    if not rows:
        return {
            "source": "local_insights", "series": [], "warnings": [],
            "metric_note": "本地库暂无 insights，趋势不可用（不是 0）",
            "official_basis": "Meta 官方只以成本相对历史广告的倍数判定疲劳；frequency 无官方阈值。",
            "auto_action": "none",
        }
    dates = sorted({str(r.get("date") or "") for r in rows if r.get("date")})
    if not dates:
        return {"source": "local_insights", "series": [], "warnings": [],
                "metric_note": "insights 缺少 date 字段，趋势不可用", "auto_action": "none"}
    end = dates[-1]
    start = (date.fromisoformat(end) - timedelta(days=days - 1)).isoformat()
    rows = [r for r in rows if start <= str(r.get("date") or "") <= end]

    buckets: dict[str, dict[str, Any]] = {}
    for row in rows:
        day = str(row.get("date") or "")
        b = buckets.setdefault(day, {
            "date": day, "spend": 0.0, "impressions": 0, "clicks": 0,
            "conversions": 0.0, "revenue": 0.0, "reach": 0,
            "currency": str(row.get("currency") or "USD"),
        })
        for f in ("spend", "impressions", "clicks", "conversions", "revenue"):
            b[f] += float(row.get(f) or 0)
        b["reach"] += int(row.get("reach") or 0)
        b["currency"] = b["currency"] or str(row.get("currency") or "USD")

    series = []
    for day in sorted(buckets):
        item = decorate(buckets[day])
        series.append({k: item.get(k) for k in (
            "date", "spend", "impressions", "clicks", "conversions", "revenue",
            "ctr", "cpc", "cpm", "cpa", "roas", "frequency", "reach", "currency")})

    warnings: list[dict[str, Any]] = []
    base = [s["cpa"] for s in series[:3] if s.get("cpa") is not None]
    latest = series[-1]
    if base and latest.get("cpa") is not None:
        avg = sum(base) / len(base)
        ratio = _ratio(latest["cpa"], avg)
        if ratio is not None and ratio >= 2:
            warnings.append({"level": "danger", "title": "疑似创意疲劳",
                             "detail": f"最新 CPA 是前 3 日均值的 {ratio} 倍（Meta 官方 ≥2 倍口径）"})
        elif ratio is not None and ratio > 1:
            warnings.append({"level": "warn", "title": "Creative limited",
                             "detail": f"最新 CPA 高于前 3 日均值 {round((ratio - 1) * 100, 1)}%（未达 2 倍）"})
    cpm_base = [s["cpm"] for s in series[:3] if s.get("cpm") is not None]
    if cpm_base and latest.get("cpm") is not None:
        avg_cpm = sum(cpm_base) / len(cpm_base)
        change = _pct(latest["cpm"], avg_cpm)
        freq_up = (latest.get("frequency") is not None and len(series) >= 4
                   and series[0].get("frequency") is not None
                   and latest["frequency"] > series[0]["frequency"] * 1.1)
        if change is not None and change >= 25 and not freq_up:
            warnings.append({"level": "warn", "title": "更像竞价压力",
                             "detail": f"CPM 上升 {change}% 但频次未同步上升，换素材通常无法解决"})

    missing = {k: sum(1 for s in series if s.get(k) is None)
               for k in ("cpa", "cpm", "frequency", "ctr")}
    note = ("缺失指标保留为空并在图上断开，不按 0 绘制；"
            "frequency 需要广告层级同步 reach 字段后才可用。")
    if missing["frequency"] == len(series):
        note += " 当前所有日期都缺少 frequency（unavailable）。"
    return {
        "source": "local_insights", "account_id": account_id, "entity_id": entity_id,
        "level": level, "platform": platform, "days": days,
        "start": start, "end": end, "series": series, "warnings": warnings,
        "missing": missing, "metric_note": note,
        "official_basis": "Meta 官方只以成本相对历史广告的倍数判定疲劳；frequency 无官方阈值。",
        "auto_action": "none",
    }
