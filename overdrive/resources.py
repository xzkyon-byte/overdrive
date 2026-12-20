"""Reusable resource pools + programmatic cross-product preview.

Mirrors the useful part of Mobgi's declarative batch flow without any of its
server-side auto-execution: resources are plain local JSON, a strategy groups
the six creation sections, and the cross engine only *previews* counts/plans.
Nothing here calls a network or writes an ad. Missing inputs are reported as
unavailable, never treated as zero.
"""
from __future__ import annotations

from itertools import product
from typing import Any

from .appstore import LocalStore

# Six resource kinds referenced by the creation form's "选择已有" pickers.
KINDS = {
    "copy": "文案库 / 文案",
    "copy_pack": "文案包",
    "audience": "定向模板",
    "geo": "地域包",
    "landing": "目标页面",
    "tracking": "第三方监测组",
    "deeplink": "深度链接",
}
KIND_LABELS = {k: v for k, v in KINDS.items()}

# Config shape hints per kind (advisory only; kept permissive for local use).
CONFIG_FIELDS: dict[str, tuple[str, ...]] = {
    "copy": ("text", "headline", "description"),
    "copy_pack": ("copies",),           # list of copy entries -> participates in cross
    "audience": ("countries", "age_range", "genders", "interests"),
    "geo": ("countries", "regions"),
    "landing": ("url", "name"),
    "tracking": ("click_url", "impression_url"),
    "deeplink": ("url", "scheme"),
}

NAMING_PLACEHOLDERS = ("日期", "时分秒", "动态标号", "剧名", "应用名称")


def expand_name(template: str, *, index: int, now: Any = None) -> str:
    """Render dynamic naming placeholders without requiring any upstream data.

    Only substitutes placeholders we can resolve locally; unknown tokens are
    left intact so the operator can see them. `<动态标号>` is 1-based.
    """
    from datetime import datetime
    now = now or datetime.now()
    out = str(template or "")
    out = out.replace("<日期>", now.strftime("%Y%m%d"))
    out = out.replace("<时分秒>", now.strftime("%H%M%S"))
    out = out.replace("<动态标号>", str(index))
    return out


def _items(store: LocalStore, kind: str, ids: list[int]) -> tuple[list[dict], list[str]]:
    """Resolve resource ids to configs; report missing/unavailable honestly."""
    valid, issues = [], []
    for rid in ids:
        row = store.get_resource(int(rid))
        if not row:
            issues.append(f"资源 #{rid} 不存在")
            continue
        if row.get("kind") != kind:
            issues.append(f"资源 #{rid} 类型不符（期望 {kind}，实际 {row.get('kind')}）")
            continue
        valid.append({"id": row["id"], "name": row.get("name", ""), "config": row.get("config") or {}})
    return valid, issues


def cross_preview(store: LocalStore, spec: dict) -> dict[str, Any]:
    """Compute the cartesian product size and a bounded sample of combinations.

    spec = {
      "strategy": <id or config>,          # optional six-section config
      "accounts": [id...],
      "geos": [resource_id...],
      "audiences": [resource_id...],
      "copy_packs": [resource_id...],
      "creatives": [id...],                # creative ids from asset library
      "landing": resource_id,
      "max_adgroups": int,                 # 1..30 split cap
      "max_ads_per_adgroup": int,          # 1..30 split cap
      "naming": "<日期>_<时分秒>_<动态标号>",
    }
    """
    spec = spec or {}
    issues: list[str] = []
    accounts = spec.get("accounts") or []
    geos, geo_issues = _items(store, "geo", [x for x in (spec.get("geos") or [])])
    audiences, aud_issues = _items(store, "audience", [x for x in (spec.get("audiences") or [])])
    packs, pack_issues = _items(store, "copy_pack", [x for x in (spec.get("copy_packs") or [])])
    creatives = spec.get("creatives") or []
    issues += geo_issues + aud_issues + pack_issues

    def cap(value: Any, default: int, field: str) -> int:
        if value in (None, ""):
            return default
        try:
            n = int(value)
        except (TypeError, ValueError):
            issues.append(f"{field} 不是整数，按默认 {default} 处理")
            return default
        if not 1 <= n <= 30:
            issues.append(f"{field} 超出 1–30 范围，按默认 {default} 处理")
            return default
        return n

    max_ag = cap(spec.get("max_adgroups"), 30, "单个系列广告组上限")
    max_ads = cap(spec.get("max_ads_per_adgroup"), 30, "单组广告上限")

    # Only accounts + creatives are required to build an ad. Geo / audience /
    # copy_pack follow Mobgi's "统一配置" mode: empty means one shared config
    # (factor 1), NOT zero and NOT unavailable.
    required = {"accounts": accounts, "creatives": creatives}
    unavailable = [name for name, vals in required.items() if not vals]
    optional = {"geos": geos, "audiences": audiences, "copy_packs": packs}
    unified = [name for name, vals in optional.items() if not vals]
    if unified:
        issues.append("以下维度未选择，按「统一配置」处理（1 份共享配置）：" + "、".join(unified))

    # copy_pack contributes len(config["copies"]) or 1 copy per pack; empty = 1 unified copy.
    if unavailable:
        copy_units = 0
    elif packs:
        copy_units = 0
        for pack in packs:
            copies = pack["config"].get("copies")
            copy_units += len(copies) if isinstance(copies, list) and copies else 1
    else:
        copy_units = 1  # 统一配置：无文案包时按 1 份共享文案计

    g = max(len(geos), 1)
    a = max(len(audiences), 1)
    c = max(len(creatives), 0)
    effective = len(accounts) * g * a * c * copy_units if not unavailable else 0
    adgroups = -(-effective // max_ads) if effective else 0
    series_count = -(-adgroups // max_ag) if adgroups else 0
    total_raw = len(accounts) * g * a * max(len(packs), 1) * c

    sample: list[dict[str, Any]] = []
    naming = str(spec.get("naming") or "<日期>_<时分秒>_<动态标号>")
    combo_iter = product(accounts or ["(无账户)"], geos or [{"name": "统一配置"}],
                         audiences or [{"name": "统一配置"}], creatives or ["(无创意)"])
    for idx, (acc, geo, aud, creative) in enumerate(list(combo_iter)[:20], start=1):
        sample.append({
            "name": expand_name(naming, index=idx),
            "account": acc,
            "geo": geo.get("name") if isinstance(geo, dict) else geo,
            "audience": aud.get("name") if isinstance(aud, dict) else aud,
            "creative": creative,
        })

    status = "ok" if not unavailable else "unavailable"
    if unavailable:
        issues.append("叉乘缺少必需维度：" + "、".join(unavailable) + "（未把缺失当作 0 返回）")
    return {
        "status": status,
        "axes": {"accounts": len(accounts), "geos": len(geos), "audiences": len(audiences),
                 "copy_packs": len(packs), "creatives": len(creatives)},
        "unified_axes": unified,
        "copy_units": copy_units,
        "max_adgroups": max_ag,
        "max_ads_per_adgroup": max_ads,
        "counts": {
            "raw_product": total_raw if not unavailable else None,
            "effective_ads": effective if not unavailable else None,
            "adgroups": adgroups if not unavailable else None,
            "series": series_count if not unavailable else None,
        },
        "split_rule": {
            "adgroups": f"每满 {max_ads} 条广告新建广告组",
            "series": f"每满 {max_ag} 个广告组新建推广系列",
        },
        "naming": naming,
        "sample": sample,
        "issues": issues,
        "mode": "preview only (no requests sent, no writes)",
        "auto_action": "none",
    }
